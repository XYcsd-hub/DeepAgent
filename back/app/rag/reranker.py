"""RAG 结果重排：默认无模型时按融合分数 + 查询覆盖率打分。

预留 BGE reranker 接入位：配置 ``settings.reranker_model_path`` 后可在此加载
本地模型；当前实现不依赖 transformers，保证离线可用。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

_TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]+")


def _query_tokens(query: str) -> set[str]:
    """查询词集合：英文按词，中文按 2-gram（与 BM25 / embedding 保持一致）。"""
    tokens: set[str] = set()
    for match in _TOKEN_PATTERN.finditer((query or "").lower()):
        piece = match.group(0)
        if piece.isascii():
            if len(piece) > 1:
                tokens.add(piece)
            continue
        if len(piece) == 1:
            tokens.add(piece)
        else:
            tokens.update(piece[index : index + 2] for index in range(len(piece) - 1))
    return {token for token in tokens if token.strip()}


class Reranker:
    """轻量重排器：融合分数（70%）+ 关键词覆盖率（30%）。"""

    def __init__(self, model_path: str | None = None) -> None:
        self.model_path = model_path or getattr(settings, "reranker_model_path", None)
        self.model = None
        if self.model_path:
            logger.info("检测到 reranker 模型路径 %s，当前使用轻量打分（未加载模型）", self.model_path)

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
            base_score = 0.5 * min(1.0, rrf_norm) + 0.5 * min(1.0, retriever_score)
            final_score = 0.65 * base_score + 0.35 * coverage
            entry = dict(item)
            entry["coverage"] = round(coverage, 4)
            entry["score"] = round(final_score, 4)
            entry["rerank_score"] = entry["score"]
            entry["retriever"] = "hybrid+rerank"
            scored.append(entry)
        scored.sort(key=lambda item: item["score"], reverse=True)
        if top_k is not None:
            scored = scored[: max(1, top_k)]
        return scored


reranker = Reranker()
