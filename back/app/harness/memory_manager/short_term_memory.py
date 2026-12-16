"""短期记忆：基于 Redis 的会话窗口消息，Redis 不可用时降级进程内存储。

存储结构为 JSON 列表，每个元素形如::

    {"role": "user", "content": "...", "metadata": {...}, "timestamp": "..."}

窗口大小与 TTL 取自 ``settings.window_memory_size`` / ``window_memory_expire``。

职责说明：
维护每个会话最近的对话窗口消息，为对话上下文组装与摘要生成提供原始输入。
核心功能：
1. 消息追加：写入消息并按窗口大小截断，只保留最近的消息。
2. 消息读取：支持读取单个会话窗口消息、消息计数与活跃会话列表。
3. 双重存储：优先读写 Redis 缓存，缓存异常或不可用时回退进程内存储。
4. 记忆清理与统计：支持清空指定会话记忆并返回存储后端统计信息。

核心流程：
1. 消息追加（ShortTermMemory.add）
写入并截断会话窗口
构造包含 role、content、metadata 与 UTC 时间戳的消息记录，在锁内读取当前消息列表、追加新消息并按 window_size 截断，再写回本地字典与 Redis 缓存。

2. 消息读取（ShortTermMemory.get / count / sessions）
获取窗口消息与会话
get 经 _read 优先读取缓存、失败回退本地存储，并刷新本地副本后返回消息副本；count 返回消息条数，sessions 返回进程内已记录的会话列表。

3. 缓存读写降级（_read / _write）
Redis 与进程内双重存储
_read 通过 cache_repository.get_json 读取列表，异常或非列表时回退 _local；_write 通过 cache_repository.set_json 写入带 TTL 的消息列表，失败仅记录警告。

4. 记忆清理（ShortTermMemory.clear）
删除会话窗口
从本地字典移除会话记录并调用 cache_repository.delete 删除对应缓存键，异常仅告警。

5. 状态统计（ShortTermMemory.stats / _redis_available）
汇总存储信息
stats 统计本地会话数、消息总数、窗口大小、TTL，并通过 _redis_available 判断当前后端为 redis 或 memory。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.database.redis.cache_repository import cache_repository

logger = logging.getLogger(__name__)


# 获取当前 UTC 时间的 ISO 字符串
def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


# 会话短期记忆：维护每个会话的窗口消息
class ShortTermMemory:
    """会话短期记忆（窗口消息）。"""

    # 初始化缓存前缀、窗口大小、TTL 与进程内兜底存储
    def __init__(self, prefix: str | None = None) -> None:
        self._lock = threading.RLock()
        self._local: dict[str, list[dict[str, Any]]] = {}
        self.prefix = prefix or getattr(
            settings, "short_term_prefix", "cs:memory:short:"
        )
        self.window_size = int(getattr(settings, "window_memory_size", 20) or 20)
        self.ttl = int(getattr(settings, "window_memory_expire", 3600) or 3600)

    # 生成会话对应的缓存键
    def _key(self, session_id: str) -> str:
        """缓存键。"""
        return f"{self.prefix}{session_id}"

    # ------------------------------------------------------------------ 写入
    # 追加一条会话消息（截断窗口后写回缓存）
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

    # 清空指定会话的短期记忆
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
    # 获取会话窗口消息（按时间正序）
    def get(self, session_id: str) -> list[dict[str, Any]]:
        """获取会话窗口消息（按时间正序）。"""
        session_id = str(session_id or "")
        with self._lock:
            messages = self._read(self._key(session_id), session_id)
            self._local[session_id] = messages
            return [dict(item) for item in messages]

    # 返回会话消息条数
    def count(self, session_id: str) -> int:
        """会话消息条数。"""
        return len(self.get(session_id))

    # 返回当前有短期记忆的会话列表（进程内视角）
    def sessions(self) -> list[str]:
        """当前有短期记忆的会话列表（进程内视角）。"""
        with self._lock:
            return sorted(self._local)

    # 返回短期记忆统计信息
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
    # 读取消息列表：缓存优先，异常或缓存未命中时回退进程内存储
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

    # 写入缓存（带 TTL），失败仅记录告警
    def _write(self, key: str, messages: list[dict[str, Any]]) -> None:
        """写入缓存（带 TTL），失败仅告警。"""
        try:
            cache_repository.set_json(key, messages, ttl=self.ttl)
        except Exception as exc:  # pragma: no cover
            logger.warning("写入短期记忆失败: %s", exc)


# 判断 Redis 是否可用（异常时视为不可用）
def _redis_available() -> bool:
    """判断 Redis 是否可用（异常时视为不可用）。"""
    try:
        from app.database.redis.connection import get_redis

        return get_redis() is not None
    except Exception:  # pragma: no cover
        return False


# 全局单例
short_term_memory = ShortTermMemory()
