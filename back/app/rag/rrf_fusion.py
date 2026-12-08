"""RRF（Reciprocal Rank Fusion）结果融合。

多路召回（BM25 / 向量）各自返回排序列表，本模块按
``score = Σ weight / (k + rank)`` 融合，无需归一化不同检索器的分数。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def _result_key(item: dict[str, Any]) -> str:
    """生成结果去重键：优先 chunk_id，其次 doc_id + 内容。"""
    chunk_id = item.get("chunk_id")
    if chunk_id:
        return str(chunk_id)
    return f"{item.get('doc_id', '')}:{hash(item.get('content', ''))}"


def rrf_fuse(
    ranked_lists: list[list[dict[str, Any]]],
    *,
    k: int = 60,
    weights: list[float] | None = None,
) -> list[dict[str, Any]]:
    """按 RRF 融合多个排序列表，返回按融合分数降序的结果。"""
    if not ranked_lists:
        return []
    if weights is None:
        weights = [1.0] * len(ranked_lists)
    if len(weights) != len(ranked_lists):
        weights = [1.0] * len(ranked_lists)

    fused: dict[str, dict[str, Any]] = {}
    for list_index, results in enumerate(ranked_lists):
        weight = weights[list_index]
        for rank, item in enumerate(results or [], start=1):
            key = _result_key(item)
            entry = fused.get(key)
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
    ordered = sorted(fused.values(), key=lambda item: item["rrf_score"], reverse=True)
    max_score = ordered[0]["rrf_score"] if ordered else 0.0
    for entry in ordered:
        entry["rrf_score"] = round(entry["rrf_score"], 6)
        entry["score"] = round(entry["rrf_score"] / max_score, 4) if max_score else 0.0
    return ordered
