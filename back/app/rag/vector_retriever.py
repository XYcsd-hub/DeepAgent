"""RAG 向量检索器：向量库召回 + 进程内余弦回退。

当 Milvus / 内存向量库为空（例如刚重启进程）而注册表中已有文本块时，
可以直接对文本块做余弦打分，保证检索链路始终可用。
"""

from __future__ import annotations

import logging
from typing import Any

from app.rag.embedding import embed_cached, embedding_service
from app.rag.vector_store import VectorStore, vector_store

logger = logging.getLogger(__name__)


class VectorRetriever:
    """向量召回器。"""

    def __init__(self, store: VectorStore | None = None) -> None:
        self.store = store or vector_store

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
            logger.warning("向量库检索异常，使用余弦回退: %s", exc)
            results = []
        if results:
            return results
        if not chunks:
            return []
        return self._cosine_search(query, chunks, top_k)

    def _cosine_search(
        self, query: str, chunks: list[dict[str, Any]], top_k: int
    ) -> list[dict[str, Any]]:
        query_vector = embedding_service.embed_text(query)
        scored: list[tuple[float, dict[str, Any]]] = []
        for chunk in chunks:
            content = chunk.get("content", "")
            if not content:
                continue
            vector = list(embed_cached(chunk.get("index_text") or content))
            score = embedding_service.cosine(query_vector, vector)
            if score > 0:
                scored.append((score, chunk))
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


vector_retriever = VectorRetriever()
