"""请求幂等：同一用户 + 幂等 key 在 600 秒内返回首次结果。

优先使用 Redis ``SET NX EX`` 占位；Redis 不可用时降级为进程内字典。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

from app.database.redis.connection import get_redis

logger = logging.getLogger(__name__)

TTL_SECONDS = 600


class IdempotencyStore:
    """幂等存储：begin 占位 / 命中返回，finish 写入最终结果。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._memory: dict[str, tuple[float, str]] = {}

    @staticmethod
    def _redis_key(key: str, user_id: Any) -> str:
        return f"chat:idem:{user_id}:{key}"

    def begin(self, key: str, user_id: Any) -> dict[str, Any] | None:
        """尝试占位。

        * 返回已有结果 dict：直接复用；
        * 返回 ``{"status": "running"}``：相同请求正在处理；
        * 返回 ``None``：本次请求获得处理权。
        """
        key = str(key or "").strip()
        if not key:
            return None
        user_id = str(user_id or "0")
        full_key = self._redis_key(key, user_id)
        now = time.time()

        client = get_redis()
        if client is not None:
            try:
                raw = client.get(full_key)
                parsed = self._parse(raw, now)
                if parsed is not None:
                    return parsed
                placeholder = json.dumps(
                    {"status": "running", "at": now}, ensure_ascii=False
                )
                acquired = client.set(full_key, placeholder, nx=True, ex=TTL_SECONDS)
                if acquired:
                    return None
                # 并发竞争：重新读取占位结果
                return self._parse(client.get(full_key), now) or {"status": "running"}
            except Exception as exc:  # pragma: no cover - Redis 降级
                logger.warning("幂等 Redis 操作失败，降级内存: %s", exc)

        with self._lock:
            item = self._memory.get(full_key)
            if item is not None:
                expire_at, raw = item
                if expire_at <= now:
                    self._memory.pop(full_key, None)
                else:
                    parsed = self._parse(raw, now)
                    if parsed is not None:
                        return parsed
            placeholder = json.dumps(
                {"status": "running", "at": now}, ensure_ascii=False
            )
            self._memory[full_key] = (now + TTL_SECONDS, placeholder)
            return None

    def finish(self, key: str, user_id: Any, result: dict[str, Any]) -> None:
        """写入最终结果，供相同 key 的后续请求复用。"""
        key = str(key or "").strip()
        if not key:
            return
        user_id = str(user_id or "0")
        full_key = self._redis_key(key, user_id)
        payload = json.dumps(
            {
                "status": "done",
                "result": result or {},
                "at": time.time(),
            },
            ensure_ascii=False,
            default=str,
        )
        client = get_redis()
        if client is not None:
            try:
                client.set(full_key, payload, ex=TTL_SECONDS)
                return
            except Exception as exc:  # pragma: no cover - Redis 降级
                logger.warning("幂等结果写入 Redis 失败，降级内存: %s", exc)
        with self._lock:
            self._memory[full_key] = (time.time() + TTL_SECONDS, payload)

    def release(self, key: str, user_id: Any) -> None:
        """释放 running 占位（执行失败时允许客户端重试）。"""
        key = str(key or "").strip()
        if not key:
            return
        full_key = self._redis_key(key, str(user_id or "0"))
        client = get_redis()
        if client is not None:
            try:
                client.delete(full_key)
                return
            except Exception as exc:  # pragma: no cover
                logger.warning("幂等占位释放失败，降级内存: %s", exc)
        with self._lock:
            self._memory.pop(full_key, None)

    def clear(self) -> None:
        """清空进程内占位（测试隔离用）。"""
        with self._lock:
            self._memory.clear()

    @staticmethod
    def _parse(raw: Any, now: float) -> dict[str, Any] | None:
        """解析占位 JSON；过期或非法返回 None。"""
        if raw is None:
            return None
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        at = float(data.get("at") or 0)
        if at and now - at > TTL_SECONDS:
            return None
        if data.get("status") == "done":
            result = data.get("result")
            return result if isinstance(result, dict) else {}
        return {"status": "running"}


idempotency_store = IdempotencyStore()

__all__ = ["IdempotencyStore", "idempotency_store", "TTL_SECONDS"]
