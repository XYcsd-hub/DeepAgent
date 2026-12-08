"""Milvus 集合管理与进程内降级向量库。"""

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


class CollectionManager:
    """对 Milvus 的轻量封装；无 Milvus 时退化为进程内余弦检索。"""

    def __init__(self, collection_name: str | None = None) -> None:
        self.collection_name = collection_name or settings.milvus_collection

    # ------------------------------------------------------------------ 集合
    def ensure_collection(self, dimension: int | None = None) -> str:
        dimension = dimension or settings.embedding_dim
        client = get_milvus()
        if client is not None:
            try:
                if not client.has_collection(self.collection_name):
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

    def has_collection(self) -> bool:
        client = get_milvus()
        if client is not None:
            try:
                return bool(client.has_collection(self.collection_name))
            except Exception:  # pragma: no cover
                pass
        return self.collection_name in _memory_collections

    def drop_collection(self) -> None:
        client = get_milvus()
        if client is not None:
            try:
                client.drop_collection(self.collection_name)
            except Exception:  # pragma: no cover
                pass
        _memory_collections.pop(self.collection_name, None)

    # ------------------------------------------------------------------ 写入
    def insert(
        self,
        texts: list[str],
        vectors: list[list[float]],
        metadata: list[dict[str, Any]] | None = None,
    ) -> list[str]:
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

    def delete(self, ids: list[str]) -> None:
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
    def search(
        self, vector: list[float], top_k: int = 3
    ) -> list[dict[str, Any]]:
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

    def count(self) -> int:
        client = get_milvus()
        if client is not None:
            try:
                stats = client.get_collection_stats(self.collection_name)
                return int(stats.get("row_count", 0))
            except Exception:  # pragma: no cover
                pass
        return len(_memory_collections.get(self.collection_name, {}))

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


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
