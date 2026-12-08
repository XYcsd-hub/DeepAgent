"""长期记忆：内容向量化后写入 Milvus（不可用时降级内存向量检索）。

embedding 使用确定性 hash 向量（默认 1024 维、归一化），保证离线可用；
元数据包含 owner_type / owner_id / importance，用于按属主过滤检索。
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import threading
import uuid
from typing import Any

from app.core.config import settings
from app.database.milvus.collection_manager import CollectionManager

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z0-9_]+")
_COLLECTION_SUFFIX = "_memory"


def embed_text(text: str, dim: int | None = None) -> list[float]:
    """把文本转换为确定性归一化向量（离线可用，无需模型）。"""
    dim = int(dim or getattr(settings, "embedding_dim", 1024) or 1024)
    vector = [0.0] * dim
    tokens = _TOKEN_RE.findall(str(text or "").lower())
    if not tokens:
        return vector
    for token in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=16).digest()
        index = int.from_bytes(digest[:8], "big") % dim
        sign = 1.0 if digest[8] % 2 == 0 else -1.0
        weight = 1.0 + digest[9] / 255.0
        vector[index] += sign * weight
    norm = math.sqrt(sum(value * value for value in vector))
    if norm:
        vector = [value / norm for value in vector]
    return vector


def _cosine(a: list[float], b: list[float]) -> float:
    """余弦相似度。"""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if not norm_a or not norm_b:
        return 0.0
    return dot / (norm_a * norm_b)


def _parse_metadata(metadata: Any) -> dict[str, Any]:
    """兼容 Milvus 返回 JSON 字符串的元数据。"""
    if isinstance(metadata, dict):
        return metadata
    if isinstance(metadata, str):
        try:
            value = json.loads(metadata)
            return value if isinstance(value, dict) else {"raw": metadata}
        except json.JSONDecodeError:
            return {"raw": metadata}
    return {}


class LongTermMemory:
    """长期向量记忆（Milvus / 内存向量）。"""

    def __init__(self, collection_name: str | None = None) -> None:
        base = str(getattr(settings, "milvus_collection", "customer_service_knowledge"))
        self.collection_name = collection_name or f"{base}{_COLLECTION_SUFFIX}"
        self.dimension = int(getattr(settings, "embedding_dim", 1024) or 1024)
        self._manager = CollectionManager(self.collection_name)
        self._lock = threading.RLock()
        # 本地兜底：即使 Milvus 与 CollectionManager 内存都不可用也能检索
        self._local: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ 写入
    def add(
        self,
        owner_type: str,
        owner_id: str,
        content: str,
        *,
        metadata: dict[str, Any] | None = None,
        importance: float = 0.5,
        memory_id: int | None = None,
    ) -> dict[str, Any]:
        """写入一条长期记忆并返回记录。"""
        content = str(content or "")
        meta = {
            "owner_type": str(owner_type or "customer"),
            "owner_id": str(owner_id or ""),
            "importance": float(importance or 0.5),
            **dict(metadata or {}),
        }
        if memory_id is not None:
            meta["memory_id"] = memory_id
        vector = embed_text(content, self.dimension)
        ids: list[str] = []
        try:
            ids = self._manager.insert([content], [vector], [meta])
        except Exception as exc:  # pragma: no cover - 依赖 Milvus
            logger.warning("长期记忆向量写入失败，使用本地兜底: %s", exc)
        doc_id = str(ids[0]) if ids else uuid.uuid4().hex
        with self._lock:
            self._local[doc_id] = {
                "id": doc_id,
                "content": content,
                "metadata": meta,
                "vector": vector,
            }
        return {
            "id": doc_id,
            "embedding_id": doc_id,
            "content": content,
            "owner_type": meta["owner_type"],
            "owner_id": meta["owner_id"],
            "importance": meta["importance"],
            "metadata": meta,
        }

    def delete(self, doc_id: str) -> bool:
        """删除一条长期记忆。"""
        doc_id = str(doc_id or "")
        if not doc_id:
            return False
        removed = False
        try:
            self._manager.delete([doc_id])
            removed = True
        except Exception as exc:  # pragma: no cover
            logger.warning("长期记忆删除失败: %s", exc)
        with self._lock:
            if self._local.pop(doc_id, None) is not None:
                removed = True
        return removed

    # ------------------------------------------------------------------ 检索
    def search(
        self, query: str, owner_id: str | None = None, top_k: int = 3
    ) -> list[dict[str, Any]]:
        """按语义相似度检索长期记忆，可按 owner_id 过滤。"""
        top_k = max(1, int(top_k or 3))
        vector = embed_text(query, self.dimension)
        fetch_k = max(top_k * 4, top_k) if owner_id else top_k
        results: list[dict[str, Any]] = []
        try:
            raw = self._manager.search(vector, top_k=fetch_k)
            for item in raw or []:
                meta = _parse_metadata(item.get("metadata"))
                if owner_id and str(meta.get("owner_id")) != str(owner_id):
                    continue
                results.append(
                    {
                        "id": str(item.get("id") or ""),
                        "content": str(item.get("text") or ""),
                        "score": round(float(item.get("score") or 0.0), 4),
                        "metadata": meta,
                        "source": "long_term",
                    }
                )
        except Exception as exc:  # pragma: no cover - 依赖 Milvus
            logger.warning("长期记忆检索失败，使用本地兜底: %s", exc)

        if len(results) < top_k:
            with self._lock:
                local_items = list(self._local.values())
            for item in local_items:
                meta = item.get("metadata") or {}
                if owner_id and str(meta.get("owner_id")) != str(owner_id):
                    continue
                score = _cosine(vector, item.get("vector") or [])
                results.append(
                    {
                        "id": item["id"],
                        "content": item["content"],
                        "score": round(score, 4),
                        "metadata": meta,
                        "source": "long_term",
                    }
                )

        deduped: dict[str, dict[str, Any]] = {}
        for item in results:
            key = item["content"]
            existing = deduped.get(key)
            if existing is None or item["score"] > existing["score"]:
                deduped[key] = item
        ordered = sorted(deduped.values(), key=lambda item: item["score"], reverse=True)
        return ordered[:top_k]

    def count(self) -> int:
        """长期记忆条数（优先 Milvus 统计）。"""
        try:
            count = int(self._manager.count())
            if count:
                return count
        except Exception:  # pragma: no cover
            pass
        with self._lock:
            return len(self._local)

    def stats(self) -> dict[str, Any]:
        """长期记忆统计。"""
        return {
            "collection": self.collection_name,
            "dimension": self.dimension,
            "count": self.count(),
        }

    def clear(self) -> None:
        """清空本地兜底数据（测试隔离用）。"""
        with self._lock:
            self._local.clear()


# 全局单例
long_term_memory = LongTermMemory()
