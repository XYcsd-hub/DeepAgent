"""短期记忆：基于 Redis 的会话窗口消息，Redis 不可用时降级进程内存储。

存储结构为 JSON 列表，每个元素形如::

    {"role": "user", "content": "...", "metadata": {...}, "timestamp": "..."}

窗口大小与 TTL 取自 ``settings.window_memory_size`` / ``window_memory_expire``。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.database.redis.cache_repository import cache_repository

logger = logging.getLogger(__name__)


def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


class ShortTermMemory:
    """会话短期记忆（窗口消息）。"""

    def __init__(self, prefix: str | None = None) -> None:
        self._lock = threading.RLock()
        self._local: dict[str, list[dict[str, Any]]] = {}
        self.prefix = prefix or getattr(
            settings, "short_term_prefix", "cs:memory:short:"
        )
        self.window_size = int(getattr(settings, "window_memory_size", 20) or 20)
        self.ttl = int(getattr(settings, "window_memory_expire", 3600) or 3600)

    def _key(self, session_id: str) -> str:
        """缓存键。"""
        return f"{self.prefix}{session_id}"

    # ------------------------------------------------------------------ 写入
    def add(
        self,
        session_id: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """追加一条消息并返回该消息记录。"""
        session_id = str(session_id or "")
        item: dict[str, Any] = {
            "role": str(role or "user"),
            "content": str(content or ""),
            "metadata": dict(metadata or {}),
            "timestamp": _utcnow_iso(),
        }
        key = self._key(session_id)
        with self._lock:
            messages = self._read(key, session_id)
            messages.append(item)
            messages = messages[-self.window_size :]
            self._local[session_id] = messages
        self._write(key, messages)
        return dict(item)

    def clear(self, session_id: str) -> None:
        """清空指定会话的短期记忆。"""
        session_id = str(session_id or "")
        with self._lock:
            self._local.pop(session_id, None)
        try:
            cache_repository.delete(self._key(session_id))
        except Exception as exc:  # pragma: no cover - 缓存异常不影响主流程
            logger.warning("清空短期记忆失败(%s): %s", session_id, exc)

    # ------------------------------------------------------------------ 查询
    def get(self, session_id: str) -> list[dict[str, Any]]:
        """获取会话窗口消息（按时间正序）。"""
        session_id = str(session_id or "")
        with self._lock:
            messages = self._read(self._key(session_id), session_id)
            self._local[session_id] = messages
            return [dict(item) for item in messages]

    def count(self, session_id: str) -> int:
        """会话消息条数。"""
        return len(self.get(session_id))

    def sessions(self) -> list[str]:
        """当前有短期记忆的会话列表（进程内视角）。"""
        with self._lock:
            return sorted(self._local)

    def stats(self) -> dict[str, Any]:
        """短期记忆统计。"""
        with self._lock:
            sessions = len(self._local)
            messages = sum(len(items) for items in self._local.values())
        return {
            "sessions": sessions,
            "messages": messages,
            "window_size": self.window_size,
            "ttl": self.ttl,
            "backend": "redis" if _redis_available() else "memory",
        }

    # ------------------------------------------------------------------ 内部
    def _read(self, key: str, session_id: str) -> list[dict[str, Any]]:
        """读取消息列表：缓存优先，异常/空则回退进程内。"""
        try:
            cached = cache_repository.get_json(key)
            if isinstance(cached, list):
                return [item for item in cached if isinstance(item, dict)]
        except Exception as exc:  # pragma: no cover - 缓存异常
            logger.warning("读取短期记忆失败(%s): %s", session_id, exc)
        with self._lock:
            return list(self._local.get(session_id, []))

    def _write(self, key: str, messages: list[dict[str, Any]]) -> None:
        """写入缓存（带 TTL），失败仅告警。"""
        try:
            cache_repository.set_json(key, messages, ttl=self.ttl)
        except Exception as exc:  # pragma: no cover
            logger.warning("写入短期记忆失败: %s", exc)


def _redis_available() -> bool:
    """判断 Redis 是否可用（异常时视为不可用）。"""
    try:
        from app.database.redis.connection import get_redis

        return get_redis() is not None
    except Exception:  # pragma: no cover
        return False


# 全局单例
short_term_memory = ShortTermMemory()
