"""RAG 向量存储：优先 Milvus，不可用时由 CollectionManager 自动降级内存检索。

本模块只负责“块 → 向量 → 存储/检索”的适配，业务逻辑在 ``rag_service``。
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings
from app.database.milvus.collection_manager import CollectionManager
from app.rag.embedding import embedding_service

logger = logging.getLogger(__name__)


class VectorStore:
    """知识库向量存储封装。"""

    def __init__(self, collection_name: str | None = None) -> None:
        self.collection_name = collection_name or settings.milvus_collection
        self._manager: CollectionManager | None = None

    @property
    def manager(self) -> CollectionManager:
        if self._manager is None:
            self._manager = CollectionManager(collection_name=self.collection_name)
        return self._manager

    # ------------------------------------------------------------------ 写入
    def add_chunks(self, chunks: list[dict[str, Any]]) -> list[str]:
        """把文本块编码并写入向量库，返回向量 ID 列表。"""
        valid = [chunk for chunk in chunks if chunk.get("content")]
        if not valid:
            return []
        # 向量使用“标题 + 正文”编码以提升主题匹配，向量库存放原始正文
        texts = [chunk["content"] for chunk in valid]
        vectors = embedding_service.embed_texts(
            [chunk.get("index_text") or chunk["content"] for chunk in valid]
        )
        metadata = []
        for chunk in valid:
            meta = dict(chunk.get("metadata") or {})
            meta.update(
                {
                    "doc_id": chunk.get("doc_id"),
                    "chunk_id": chunk.get("chunk_id"),
                    "title": meta.get("title", ""),
                    "source": meta.get("source", "knowledge"),
                }
            )
            metadata.append(meta)
        try:
            ids = self.manager.insert(texts, vectors, metadata)
            logger.info("向量库写入 %s 个文本块", len(ids))
            return ids
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("向量库写入失败: %s", exc)
            return []

    # ------------------------------------------------------------------ 检索
    def search(self, query: str, top_k: int = 10) -> list[dict[str, Any]]:
        """按查询文本做向量检索。"""
        if not query.strip():
            return []
        vector = embedding_service.embed_text(query)
        try:
            raw_results = self.manager.search(vector, top_k=top_k)
        except Exception as exc:  # pragma: no cover
            logger.warning("向量检索失败: %s", exc)
            return []
        results: list[dict[str, Any]] = []
        for item in raw_results or []:
            metadata = item.get("metadata") or {}
            if isinstance(metadata, str):
                metadata = {"raw": metadata}
            results.append(
                {
                    "chunk_id": metadata.get("chunk_id") or item.get("id"),
                    "doc_id": metadata.get("doc_id"),
                    "content": item.get("text", ""),
                    "score": round(float(item.get("score", 0.0)), 4),
                    "metadata": metadata,
                    "source": metadata.get("source", "knowledge"),
                    "retriever": "vector",
                }
            )
        return results

    # ------------------------------------------------------------------ 维护
    def count(self) -> int:
        try:
            return int(self.manager.count())
        except Exception:  # pragma: no cover
            return 0

    def reset(self) -> None:
        """清空集合（删除文档后重建索引时使用）。"""
        try:
            self.manager.drop_collection()
            self.manager.ensure_collection()
        except Exception as exc:  # pragma: no cover
            logger.warning("重置向量集合失败: %s", exc)


vector_store = VectorStore()
