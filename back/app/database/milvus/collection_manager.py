"""
Milvus 集合管理与进程内降级向量库。

实现了五个核心功能：
1. 集合管理：创建、删除、判断集合是否存在。
2. 向量写入：批量插入文本、向量与元数据，失败时降级到内存。
3. 向量检索：按余弦相似度返回 top_k 结果。
4. 数据统计：统计集合中的记录数量。
5. 内存降级：无 Milvus 时使用进程内字典与余弦计算完成检索。

核心流程：
1. 集合生命周期管理（CollectionManager.ensure_collection / has_collection / drop_collection）
确保集合可用
优先在 Milvus 中检查、创建或删除集合；连接不可用或操作失败时，退化为进程内字典集合（_memory_collections）。

2. 向量写入与删除（CollectionManager.insert / delete）
维护文档与向量数据
将文本、向量与元数据批量写入 Milvus 或内存降级存储，返回文档 ID；删除时同步清理 Milvus 与内存数据。

3. 相似度检索（CollectionManager.search / _normalize / _cosine）
召回最相似文档
优先调用 Milvus 按余弦相似度检索 top_k 并统一结果结构；失败时遍历内存数据用 _cosine 计算相似度并排序返回。

4. 数据统计（CollectionManager.count）
统计集合规模
从 Milvus 集合统计信息读取行数，不可用时返回内存降级存储中的记录数量。
"""

from __future__ import annotations

import json
import logging
import math
import uuid
from typing import Any

from app.core.config import settings
from app.database.milvus.connection import get_milvus

logger = logging.getLogger(__name__)

# collection -> id -> {"vector": [...], "text": str, "metadata": dict}
_memory_collections: dict[str, dict[str, dict[str, Any]]] = {}


# 向量集合管理器
class CollectionManager:
    """对 Milvus 的轻量封装；无 Milvus 时退化为进程内余弦检索。"""

    # ---- 初始化集合名称
    def __init__(self, collection_name: str | None = None) -> None:
        self.collection_name = collection_name or settings.milvus_collection

    # ------------------------------------------------------------------ 集合
    # ---- 确保集合存在（不存在则创建）
    def ensure_collection(self, dimension: int | None = None) -> str:
        """确保集合存在并返回当前后端类型（milvus / memory）。"""
        dimension = dimension or settings.embedding_dim
        client = get_milvus()
        if client is not None:
            try:
                if not client.has_collection(self.collection_name):
                    # auto_id=True 表示主键由 Milvus 自动生成
                    client.create_collection(
                        collection_name=self.collection_name,
                        dimension=dimension,
                        primary_field_name="id",
                        vector_field_name="vector",
                        auto_id=True,
                        metric_type="COSINE",
                    )
                    logger.info("已创建 Milvus 集合 %s (dim=%s)", self.collection_name, dimension)
                return "milvus"
            except Exception as exc:  # pragma: no cover
                logger.warning("Milvus 集合操作失败，降级内存向量库: %s", exc)
        _memory_collections.setdefault(self.collection_name, {})
        return "memory"

    # ---- 判断集合是否存在
    def has_collection(self) -> bool:
        """判断当前集合在 Milvus 或内存中是否存在。"""
        client = get_milvus()
        if client is not None:
            try:
                return bool(client.has_collection(self.collection_name))
            except Exception:  # pragma: no cover
                pass
        return self.collection_name in _memory_collections

    # ---- 删除集合
    def drop_collection(self) -> None:
        """删除 Milvus 集合并清理对应的内存降级数据。"""
        client = get_milvus()
        if client is not None:
            try:
                client.drop_collection(self.collection_name)
            except Exception:  # pragma: no cover
                pass
        _memory_collections.pop(self.collection_name, None)

    # ------------------------------------------------------------------ 写入
    # ---- 批量写入文本与向量
    def insert(
        self,
        texts: list[str],
        vectors: list[list[float]],
        metadata: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        """批量插入文本、向量与元数据，返回生成的文档 ID 列表。"""
        metadata = metadata or [{} for _ in texts]
        backend = self.ensure_collection(len(vectors[0]) if vectors else None)
        ids: list[str] = []
        if backend == "milvus":
            client = get_milvus()
            rows = [
                {"vector": vector, "text": text, "metadata": json.dumps(meta, ensure_ascii=False, default=str)}
                for text, vector, meta in zip(texts, vectors, metadata)
            ]
            try:
                result = client.insert(collection_name=self.collection_name, data=rows)
                ids = [str(item) for item in (result.get("ids") or [])]
                return ids
            except Exception as exc:  # pragma: no cover
                logger.warning("Milvus 写入失败，降级内存向量库: %s", exc)
        store = _memory_collections.setdefault(self.collection_name, {})
        for text, vector, meta in zip(texts, vectors, metadata):
            doc_id = uuid.uuid4().hex
            store[doc_id] = {"vector": vector, "text": text, "metadata": meta}
            ids.append(doc_id)
        return ids

    # ---- 按 ID 删除数据
    def delete(self, ids: list[str]) -> None:
        """从 Milvus 与内存降级存储中删除指定文档。"""
        client = get_milvus()
        if client is not None:
            try:
                client.delete(collection_name=self.collection_name, ids=ids)
            except Exception:  # pragma: no cover
                pass
        store = _memory_collections.get(self.collection_name, {})
        for doc_id in ids:
            store.pop(doc_id, None)

    # ------------------------------------------------------------------ 检索
    # ---- 向量相似度检索
    def search(
        self, vector: list[float], top_k: int = 3
    ) -> list[dict[str, Any]]:
        """按余弦相似度检索最相似的 top_k 条记录。"""
        client = get_milvus()
        if client is not None:
            try:
                raw = client.search(
                    collection_name=self.collection_name,
                    data=[vector],
                    limit=top_k,
                    output_fields=["text", "metadata"],
                )
                return self._normalize(raw)
            except Exception as exc:  # pragma: no cover
                logger.warning("Milvus 检索失败，降级内存检索: %s", exc)
        # 内存降级检索：逐条计算余弦相似度并排序
        store = _memory_collections.get(self.collection_name, {})
        scored = [
            {
                "id": doc_id,
                "text": item["text"],
                "score": _cosine(vector, item["vector"]),
                "metadata": item.get("metadata", {}),
            }
            for doc_id, item in store.items()
        ]
        scored.sort(key=lambda item: item["score"], reverse=True)
        return scored[:top_k]

    # ---- 统计记录数量
    def count(self) -> int:
        """返回集合中的记录数量（Milvus 或内存降级存储）。"""
        client = get_milvus()
        if client is not None:
            try:
                stats = client.get_collection_stats(self.collection_name)
                return int(stats.get("row_count", 0))
            except Exception:  # pragma: no cover
                pass
        return len(_memory_collections.get(self.collection_name, {}))

    # ---- 统一检索结果结构
    @staticmethod
    def _normalize(raw: Any) -> list[dict[str, Any]]:
        """兼容不同 pymilvus 版本的检索返回结构。"""
        results: list[dict[str, Any]] = []
        try:
            hits = raw[0] if raw and isinstance(raw[0], list) else raw
        except (IndexError, TypeError):
            return results
        for hit in hits or []:
            if isinstance(hit, dict):
                entity = hit.get("entity", hit)
                meta = entity.get("metadata", {})
                if isinstance(meta, str):
                    try:
                        meta = json.loads(meta)
                    except json.JSONDecodeError:
                        meta = {"raw": meta}
                results.append(
                    {
                        "id": hit.get("id"),
                        "text": entity.get("text", ""),
                        "score": hit.get("distance", hit.get("score", 0.0)),
                        "metadata": meta,
                    }
                )
        return results


# 计算两个向量的余弦相似度
def _cosine(a: list[float], b: list[float]) -> float:
    """计算两个等长向量的余弦相似度，维度不一致或零向量返回 0.0。"""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
