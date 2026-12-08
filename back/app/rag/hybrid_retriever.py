"""RAG 混合检索：BM25 关键词召回 + 向量语义召回，经 RRF 融合排序。"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings
from app.rag.bm25_retriever import BM25Retriever
from app.rag.rrf_fusion import rrf_fuse
from app.rag.vector_retriever import VectorRetriever

logger = logging.getLogger(__name__)


class HybridRetriever:
    """混合召回器（BM25 + 向量 + RRF）。"""

    def __init__(
        self,
        bm25: BM25Retriever | None = None,
        vector: VectorRetriever | None = None,
        candidate_k: int | None = None,
        rrf_k: int = 60,
    ) -> None:
        self.bm25 = bm25 or BM25Retriever()
        self.vector = vector or VectorRetriever()
        self.candidate_k = int(candidate_k or getattr(settings, "rag_candidate_k", 10) or 10)
        self.rrf_k = rrf_k

    def retrieve(
        self,
        query: str,
        chunks: list[dict[str, Any]],
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """执行混合检索，返回按 RRF 分数排序的候选。"""
        if not query.strip() or not chunks:
            return []
        bm25_results = self.bm25.search(query, top_k=self.candidate_k)
        vector_results = self.vector.search(query, top_k=self.candidate_k, chunks=chunks)
        if not bm25_results and not vector_results:
            return []
        fused = rrf_fuse(
            [bm25_results, vector_results],
            k=self.rrf_k,
            weights=[1.0, 1.0],
        )
        return fused[:top_k]


hybrid_retriever = HybridRetriever()
