"""RAG 向量存储：优先 Milvus，不可用时由 CollectionManager 自动降级内存检索。

本模块只负责“块 → 向量 → 存储/检索”的适配，业务逻辑在 ``rag_service``。

核心功能：
1. manager 属性：延迟创建 CollectionManager，避免启动时立即连接 Milvus。
2. add_chunks：把文本块编码为向量并连同元数据写入向量库。
3. search：把查询文本编码后向向量库检索并整理返回结构。
4. count / reset：统计向量数量与清空重建集合。

核心流程：
1. 延迟连接（VectorStore.manager）
按需创建集合管理器
初始化保存 collection_name 并将 _manager 置空，首次访问 manager 属性时才创建 CollectionManager 连接 Milvus。

2. 向量写入（VectorStore.add_chunks）
编码文本并入库
过滤无正文块后用 index_text 或正文调用 embedding_service.embed_texts 生成向量，补充 doc_id、chunk_id、title、source 元数据并调用 manager.insert，异常时返回空列表。

3. 向量检索（VectorStore.search）
查询并整理结果
将查询文本编码后调用 manager.search 获取原始结果，兼容字符串或字典元数据并统一整理为 chunk_id、doc_id、content、score、metadata、source 与 retriever 字段。

4. 数量统计与重置（count / reset）
维护向量集合
count 返回向量记录数（异常返回 0），reset 依次 drop_collection 与 ensure_collection 清空并重建集合；模块底部导出全局单例 vector_store。
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings
from app.database.milvus.collection_manager import CollectionManager
from app.rag.embedding import embedding_service

logger = logging.getLogger(__name__)


# 知识库向量存储封装
class VectorStore:
    """知识库向量存储封装。"""

    # 初始化集合名称与未创建的连接管理器
    def __init__(self, collection_name: str | None = None) -> None:
        self.collection_name = collection_name or settings.milvus_collection
        self._manager: CollectionManager | None = None

    # 延迟创建并返回底层 CollectionManager
    @property
    def manager(self) -> CollectionManager:
        if self._manager is None:
            self._manager = CollectionManager(collection_name=self.collection_name)
        return self._manager

    # ------------------------------------------------------------------ 写入
    # 把文本块编码并写入向量库，返回向量 ID 列表
    def add_chunks(self, chunks: list[dict[str, Any]]) -> list[str]:
        """把文本块编码并写入向量库，返回向量 ID 列表。"""
        # 过滤掉没有正文的无效块
        valid = [chunk for chunk in chunks if chunk.get("content")]
        if not valid:
            return []
        # 向量使用“标题 + 正文”编码以提升主题匹配，向量库存放原始正文
        texts = [chunk["content"] for chunk in valid]
        vectors = embedding_service.embed_texts(
            [chunk.get("index_text") or chunk["content"] for chunk in valid]
        )
        metadata = []
        # 为每个块补充 doc_id / chunk_id / title / source 等元数据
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
            # 写入失败时返回空列表，由调用方决定是否降级
            logger.warning("向量库写入失败: %s", exc)
            return []

    # ------------------------------------------------------------------ 检索
    # 按查询文本做向量检索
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
        # 兼容元数据为字符串或字典两种情况，并整理返回结构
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
    # 返回向量库中的记录数量（异常时返回 0）
    def count(self) -> int:
        try:
            return int(self.manager.count())
        except Exception:  # pragma: no cover
            return 0

    # 清空并重建向量集合
    def reset(self) -> None:
        """清空集合（删除文档后重建索引时使用）。"""
        try:
            self.manager.drop_collection()
            self.manager.ensure_collection()
        except Exception as exc:  # pragma: no cover
            logger.warning("重置向量集合失败: %s", exc)


# 全局单例：默认向量存储
vector_store = VectorStore()
