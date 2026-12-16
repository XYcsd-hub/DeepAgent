"""RAG 向量检索器：向量库召回 + 进程内余弦回退。

当 Milvus / 内存向量库为空（例如刚重启进程）而注册表中已有文本块时，
可以直接对文本块做余弦打分，保证检索链路始终可用。

核心功能：
1. VectorRetriever.search：优先从向量库召回，异常或为空时退化为余弦检索。
2. VectorRetriever._cosine_search：对传入文本块即时编码并计算余弦相似度排序。
3. 统一整理返回结构（chunk_id、doc_id、content、score、metadata、source）。

核心流程：
1. 初始化存储（VectorRetriever.__init__）
绑定向量库
使用传入的 VectorStore 或默认全局单例 vector_store 作为底层存储。

2. 向量库召回（VectorRetriever.search）
优先查询向量库
查询为空时返回空列表；调用 store.search 获取结果，异常时记录告警并置空，有结果直接返回。

3. 余弦回退检索（VectorRetriever._cosine_search）
无向量数据时即时检索
向量库无结果且传入 chunks 时，对查询编码后逐块用 embed_cached 编码计算余弦相似度，过滤非正分并按相似度降序取 Top-K，整理为统一结果结构。
"""

from __future__ import annotations

import logging
from typing import Any

from app.rag.embedding import embed_cached, embedding_service
from app.rag.vector_store import VectorStore, vector_store

logger = logging.getLogger(__name__)


# 向量召回器：向量库检索 + 进程内余弦回退
class VectorRetriever:
    """向量召回器。"""

    # 初始化所依赖的向量存储
    def __init__(self, store: VectorStore | None = None) -> None:
        self.store = store or vector_store

    # 执行向量检索，向量库为空时回退到余弦检索
    def search(
        self,
        query: str,
        top_k: int = 10,
        chunks: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """向量检索；向量库为空时退化为对 chunks 的余弦检索。"""
        if not query.strip():
            return []
        try:
            results = self.store.search(query, top_k=top_k)
        except Exception as exc:  # pragma: no cover
            # 向量库访问异常时记录告警并走回退逻辑
            logger.warning("向量库检索异常，使用余弦回退: %s", exc)
            results = []
        if results:
            return results
        # 向量库无结果且没有提供文本块时只能返回空
        if not chunks:
            return []
        return self._cosine_search(query, chunks, top_k)

    # 对文本块即时计算余弦相似度并返回 Top-K
    def _cosine_search(
        self, query: str, chunks: list[dict[str, Any]], top_k: int
    ) -> list[dict[str, Any]]:
        query_vector = embedding_service.embed_text(query)
        scored: list[tuple[float, dict[str, Any]]] = []
        # 逐块编码并计算与查询向量的余弦相似度
        for chunk in chunks:
            content = chunk.get("content", "")
            if not content:
                continue
            vector = list(embed_cached(chunk.get("index_text") or content))
            score = embedding_service.cosine(query_vector, vector)
            if score > 0:
                scored.append((score, chunk))
        # 按相似度从高到低排序并取前 top_k 个
        scored.sort(key=lambda item: item[0], reverse=True)
        results: list[dict[str, Any]] = []
        for score, chunk in scored[:top_k]:
            results.append(
                {
                    "chunk_id": chunk.get("chunk_id"),
                    "doc_id": chunk.get("doc_id"),
                    "content": chunk.get("content", ""),
                    "score": round(score, 4),
                    "metadata": dict(chunk.get("metadata") or {}),
                    "source": (chunk.get("metadata") or {}).get("source", "knowledge"),
                    "retriever": "vector",
                }
            )
        return results


# 全局单例：默认向量召回器
vector_retriever = VectorRetriever()
