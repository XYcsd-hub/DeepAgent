"""RAG 混合检索：BM25 关键词召回 + 向量语义召回，经 RRF 融合排序。

核心功能：
1. 同时调用 BM25Retriever 与 VectorRetriever 两路召回候选文本块。
2. 通过 rrf_fuse 按 RRF 公式融合多路排序结果，避免不同检索器分数量纲差异。
3. 按 top_k 截断并返回排序后的候选列表。

核心流程：
1. 初始化组件（HybridRetriever.__init__）
配置两路检索器
创建或复用 BM25Retriever 与 VectorRetriever，读取 settings.rag_candidate_k（默认 10）作为候选数并保存 rrf_k（默认 60）。

2. 双路召回（BM25Retriever.search / VectorRetriever.search）
获取两路候选结果
查询为空或无文本块时直接返回空列表，否则分别用 BM25 与向量检索各召回 candidate_k 个候选。

3. RRF 融合（rrf_fuse）
合并多路排序结果
当两路均无结果时返回空列表，否则以等权重 [1.0, 1.0] 与 rrf_k 调用 rrf_fuse 按 RRF 公式融合排序。

4. 截断返回（HybridRetriever.retrieve）
输出最终候选
截取融合结果的前 top_k 条返回；模块底部提供默认全局单例 hybrid_retriever。
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings
from app.rag.bm25_retriever import BM25Retriever
from app.rag.rrf_fusion import rrf_fuse
from app.rag.vector_retriever import VectorRetriever

logger = logging.getLogger(__name__)


# 混合召回器：组合 BM25 与向量检索
class HybridRetriever:
    """混合召回器（BM25 + 向量 + RRF）。"""

    # 初始化两路检索器与融合参数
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

    # 执行混合检索并返回 RRF 融合后的候选
    def retrieve(
        self,
        query: str,
        chunks: list[dict[str, Any]],
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """执行混合检索，返回按 RRF 分数排序的候选。"""
        if not query.strip() or not chunks:
            return []
        # 两路各自召回 candidate_k 个候选，再统一融合
        bm25_results = self.bm25.search(query, top_k=self.candidate_k)
        vector_results = self.vector.search(query, top_k=self.candidate_k, chunks=chunks)
        if not bm25_results and not vector_results:
            return []
        # 两路权重相同，按 RRF 公式合并排序
        fused = rrf_fuse(
            [bm25_results, vector_results],
            k=self.rrf_k,
            weights=[1.0, 1.0],
        )
        return fused[:top_k]


# 全局单例：默认混合检索器
hybrid_retriever = HybridRetriever()
