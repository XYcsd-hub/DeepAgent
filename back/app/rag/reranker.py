"""RAG 结果重排：默认无模型时按融合分数 + 查询覆盖率打分。

预留 BGE reranker 接入位：配置 ``settings.reranker_model_path`` 后可在此加载
本地模型；当前实现不依赖 transformers，保证离线可用。

核心功能：
1. _query_tokens：把查询拆分为英文词与中文 2-gram 集合。
2. Reranker.rerank：结合 RRF 归一化分数、原始召回分数与查询词覆盖率重新打分。
3. 按最终分数降序排序并按 top_k 截断候选结果。

核心流程：
1. 查询分词（_query_tokens）
生成查询词集合
用正则提取英文/数字词（长度大于 1）与连续中文字段，中文单字直接保留、多字切成 2-gram，返回去重词集合。

2. 命中覆盖率计算（Reranker.rerank）
评估查询词匹配程度
转小写后统计查询词集合中出现在正文里的数量，除以查询词总数得到 coverage，无查询词时为 0。

3. 重新打分（Reranker.rerank）
综合多路信号计算最终分
取候选的 RRF 归一化分数与 retriever_scores 平均召回分各占一半作为 base_score，再按 0.65 * base_score + 0.35 * coverage 计算 final_score，写回 coverage、score、rerank_score 与 retriever 字段。

4. 排序截断与导出（rerank / reranker）
输出重排结果
按 score 降序排序并在指定 top_k 时截断返回，模块底部提供默认全局单例 reranker。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

# 提取英文/数字词与连续中文字段的匹配模式
_TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]+")


# 生成查询词集合（英文按词，中文按 2-gram）
def _query_tokens(query: str) -> set[str]:
    """查询词集合：英文按词，中文按 2-gram（与 BM25 / embedding 保持一致）。"""
    tokens: set[str] = set()
    for match in _TOKEN_PATTERN.finditer((query or "").lower()):
        piece = match.group(0)
        if piece.isascii():
            if len(piece) > 1:
                tokens.add(piece)
            continue
        # 中文单字直接保留，多字片段切成 2-gram
        if len(piece) == 1:
            tokens.add(piece)
        else:
            tokens.update(piece[index : index + 2] for index in range(len(piece) - 1))
    return {token for token in tokens if token.strip()}


# 轻量重排器：融合分数 + 关键词覆盖率
class Reranker:
    """轻量重排器：融合分数（70%）+ 关键词覆盖率（30%）。"""

    # 初始化重排器配置（预留模型路径，当前不加载本地模型）
    def __init__(self, model_path: str | None = None) -> None:
        self.model_path = model_path or getattr(settings, "reranker_model_path", None)
        self.model = None
        if self.model_path:
            logger.info("检测到 reranker 模型路径 %s，当前使用轻量打分（未加载模型）", self.model_path)

    # 对候选结果重新打分并截断
    def rerank(
        self,
        query: str,
        candidates: list[dict[str, Any]],
        top_k: int | None = None,
    ) -> list[dict[str, Any]]:
        """对候选结果重新打分并截断。"""
        if not candidates:
            return []
        tokens = _query_tokens(query)
        scored: list[dict[str, Any]] = []
        for item in candidates:
            content = item.get("content", "")
            coverage = 0.0
            # 计算查询词在文本中的命中覆盖率
            if tokens:
                content_lower = content.lower()
                hits = sum(1 for token in tokens if token in content_lower)
                coverage = hits / len(tokens)
            # RRF 归一化分数 + 原始召回分数 + 查询词覆盖率
            rrf_norm = float(item.get("score", 0.0) or 0.0)
            retriever_scores = [
                float(value)
                for value in (item.get("retriever_scores") or {}).values()
                if value is not None
            ]
            retriever_score = (
                sum(retriever_scores) / len(retriever_scores) if retriever_scores else rrf_norm
            )
            # 基础分 = RRF 分数与召回分数各占一半，再与覆盖率加权得到最终分
            base_score = 0.5 * min(1.0, rrf_norm) + 0.5 * min(1.0, retriever_score)
            final_score = 0.65 * base_score + 0.35 * coverage
            # 复制候选并写回覆盖率与重排后的分数
            entry = dict(item)
            entry["coverage"] = round(coverage, 4)
            entry["score"] = round(final_score, 4)
            entry["rerank_score"] = entry["score"]
            entry["retriever"] = "hybrid+rerank"
            scored.append(entry)
        # 按最终分数降序排序，按需截断
        scored.sort(key=lambda item: item["score"], reverse=True)
        if top_k is not None:
            scored = scored[: max(1, top_k)]
        return scored


# 全局单例：默认重排器
reranker = Reranker()
