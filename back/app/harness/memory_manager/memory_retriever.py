"""记忆检索：向量语义检索 + 数据库关键词兜底，融合排序后返回。

Milvus 不可用时由 ``LongTermMemory`` 自动降级内存向量；
数据库不可用时仅使用向量结果，任何异常都只记录 warning。
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.harness.memory_manager.long_term_memory import long_term_memory

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z0-9_]+")


class MemoryRetriever:
    """记忆检索器：融合向量检索与关键词检索。"""

    def __init__(self, long_term: Any | None = None) -> None:
        self._long_term = long_term or long_term_memory
        self._manager: Any | None = None
        self._db_warned = False

    def bind(self, manager: Any) -> None:
        """绑定 MemoryManager，用于检索画像/摘要等本地记忆。"""
        self._manager = manager

    # ------------------------------------------------------------------ 检索
    def retrieve(
        self, query: str, owner_id: str | None = None, top_k: int = 3
    ) -> list[dict[str, Any]]:
        """按查询语句检索记忆（向量优先，关键词补充）。"""
        query = str(query or "").strip()
        top_k = max(1, int(top_k or 3))
        if not query:
            return []

        results: list[dict[str, Any]] = []
        try:
            results.extend(
                self._long_term.search(query, owner_id=owner_id, top_k=top_k)
            )
        except Exception as exc:  # pragma: no cover - 长期记忆降级
            logger.warning("长期记忆检索失败: %s", exc)

        if len(results) < top_k:
            try:
                results.extend(
                    self.keyword_search(query, owner_id=owner_id, limit=top_k * 5)
                )
            except Exception as exc:  # pragma: no cover
                logger.warning("记忆关键词检索失败: %s", exc)

        deduped: dict[str, dict[str, Any]] = {}
        for item in results:
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            existing = deduped.get(content)
            if existing is None or float(item.get("score") or 0) > float(
                existing.get("score") or 0
            ):
                deduped[content] = item
        ordered = sorted(
            deduped.values(), key=lambda item: float(item.get("score") or 0), reverse=True
        )
        return ordered[:top_k]

    def keyword_search(
        self, query: str, owner_id: str | None = None, limit: int = 30
    ) -> list[dict[str, Any]]:
        """在本地长期记忆副本中做关键词检索（无 memories 表，不查数据库）。"""
        query = str(query or "").strip()
        if not query:
            return []
        limit = max(1, int(limit or 1))
        local = getattr(self._long_term, "_local", {}) or {}
        results: list[dict[str, Any]] = []
        for item in list(local.values()):
            metadata = item.get("metadata") or {}
            item_owner = str(metadata.get("owner_id") or "")
            if owner_id is not None and item_owner != str(owner_id):
                continue
            content = str(item.get("content") or "")
            if not content:
                continue
            score = self._keyword_score(query, content)
            if score <= 0:
                continue
            results.append(
                {
                    "id": str(item.get("id") or ""),
                    "content": content,
                    "score": round(score, 4),
                    "owner_id": item_owner or None,
                    "scope": str(metadata.get("scope") or "long_term"),
                    "metadata": metadata,
                    "source": "keyword",
                }
            )

        # 画像与摘要记忆不在 long_term._local 中，需要从 MemoryManager 读取
        manager = self._manager
        if manager is not None:
            profile_items = getattr(getattr(manager, "profile", None), "_local", {}) or {}
            for key, value in list(profile_items.items()):
                if owner_id is not None and str(key) != str(owner_id):
                    continue
                content = json.dumps(value, ensure_ascii=False, default=str)
                score = self._keyword_score(query, content)
                if score <= 0:
                    continue
                results.append(
                    {
                        "id": None,
                        "content": content,
                        "score": round(score, 4),
                        "owner_id": str(key),
                        "scope": "profile",
                        "metadata": {"owner_id": str(key)},
                        "source": "keyword",
                    }
                )
            summary_items = getattr(getattr(manager, "summary", None), "_local", {}) or {}
            for key, text in list(summary_items.items()):
                if owner_id is not None and str(key) != str(owner_id):
                    continue
                content = str(text or "")
                score = self._keyword_score(query, content)
                if score <= 0:
                    continue
                results.append(
                    {
                        "id": None,
                        "content": content,
                        "score": round(score, 4),
                        "owner_id": str(key),
                        "scope": "summary",
                        "metadata": {"session_id": str(key)},
                        "source": "keyword",
                    }
                )

        results.sort(key=lambda item: float(item.get("score") or 0), reverse=True)
        return results[:limit]

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _keyword_score(query: str, text: str) -> float:
        """计算关键词重合度（0~1）。"""
        query_tokens = set(_TOKEN_RE.findall(str(query or "").lower()))
        if not query_tokens:
            return 0.0
        text_lower = str(text or "").lower()
        hits = sum(1 for token in query_tokens if token in text_lower)
        score = hits / len(query_tokens)
        if str(query or "").lower() in text_lower:
            score = min(1.0, score + 0.2)
        return score


# 全局单例
memory_retriever = MemoryRetriever()
