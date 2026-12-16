"""RRF（Reciprocal Rank Fusion）结果融合。

多路召回（BM25 / 向量）各自返回排序列表，本模块按
``score = Σ weight / (k + rank)`` 融合，无需归一化不同检索器的分数。

核心功能：
1. _result_key：为每个结果生成去重键，优先使用 chunk_id。
2. rrf_fuse：遍历各路排序列表累加 RRF 贡献分数，合并同一文本块的信息。
3. 归一化融合分数并返回按分数降序排列的结果列表。

核心流程：
1. 去重键生成（_result_key）
识别同一文本块
优先使用 chunk_id 作为键，缺失时用 doc_id 与内容哈希拼接成键，用于合并不同检索器命中的同一结果。

2. 分数累加（rrf_fuse）
计算各路 RRF 贡献
未提供权重或数量不匹配时默认各路权重为 1，遍历每路结果按 rank 从 1 开始累加 weight / (k + rank)，并合并来源、retriever_scores 与更完整的 content、metadata。

3. 归一化排序（rrf_fuse）
输出融合结果
按 rrf_score 降序排序，保留 6 位小数并用最高分将 score 归一化到 0~1 后返回。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


# 生成结果去重键：优先 chunk_id，其次 doc_id + 内容哈希
def _result_key(item: dict[str, Any]) -> str:
    """生成结果去重键：优先 chunk_id，其次 doc_id + 内容。"""
    chunk_id = item.get("chunk_id")
    if chunk_id:
        return str(chunk_id)
    return f"{item.get('doc_id', '')}:{hash(item.get('content', ''))}"


# RRF 融合多个排序列表
def rrf_fuse(
    ranked_lists: list[list[dict[str, Any]]],
    *,
    k: int = 60,
    weights: list[float] | None = None,
) -> list[dict[str, Any]]:
    """按 RRF 融合多个排序列表，返回按融合分数降序的结果。"""
    if not ranked_lists:
        return []
    # 未指定权重时默认各路权重均为 1；权重数量不匹配则重置为默认值
    if weights is None:
        weights = [1.0] * len(ranked_lists)
    if len(weights) != len(ranked_lists):
        weights = [1.0] * len(ranked_lists)

    fused: dict[str, dict[str, Any]] = {}
    # 逐路逐条累加 RRF 分数：排名越靠前贡献越大
    for list_index, results in enumerate(ranked_lists):
        weight = weights[list_index]
        for rank, item in enumerate(results or [], start=1):
            key = _result_key(item)
            entry = fused.get(key)
            # 首次遇到该文本块时初始化融合记录
            if entry is None:
                entry = {
                    "chunk_id": item.get("chunk_id"),
                    "doc_id": item.get("doc_id"),
                    "content": item.get("content", ""),
                    "metadata": dict(item.get("metadata") or {}),
                    "source": item.get("source", "knowledge"),
                    "rrf_score": 0.0,
                    "retrievers": [],
                    "retriever_scores": {},
                }
                fused[key] = entry
            # 按公式 weight / (k + rank) 计算当前路贡献并累加
            contribution = weight / (k + rank)
            entry["rrf_score"] += contribution
            entry["retrievers"].append(item.get("retriever", f"list{list_index}"))
            entry["retriever_scores"][item.get("retriever", f"list{list_index}")] = item.get(
                "score", 0.0
            )
            # 保留信息更完整的 content / metadata
            if len(item.get("content", "")) > len(entry.get("content", "")):
                entry["content"] = item["content"]
            if item.get("metadata"):
                entry["metadata"].update(item["metadata"])
    # 按融合分数从高到低排序，并用最高分归一化到 0~1
    ordered = sorted(fused.values(), key=lambda item: item["rrf_score"], reverse=True)
    max_score = ordered[0]["rrf_score"] if ordered else 0.0
    for entry in ordered:
        entry["rrf_score"] = round(entry["rrf_score"], 6)
        entry["score"] = round(entry["rrf_score"] / max_score, 4) if max_score else 0.0
    return ordered
