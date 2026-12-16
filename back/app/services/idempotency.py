"""请求幂等：同一用户 + 幂等 key 在 600 秒内返回首次结果。

核心业务流程：
1. begin：尝试用键占位，命中已有结果直接复用，正在处理则标记 running，否则本次获得处理权。
2. finish：将最终结果写入存储，供相同 key 的后续请求复用。
3. release：执行失败时释放占位，允许客户端重试。

优先使用 Redis ``SET NX EX`` 占位；Redis 不可用时降级为进程内字典。

核心流程：
1. 键构造（IdempotencyStore._redis_key）
隔离用户与请求
按 ``chat:idem:{user_id}:{key}`` 拼接存储键，空 key 直接跳过幂等处理。

2. 占位与命中判断（IdempotencyStore.begin / _parse）
裁决请求归属
读取并解析已有记录：status=done 返回首次结果，status=running 返回处理中标记，否则用 SET NX EX 或加锁写入占位并返回 None 获得处理权。

3. 结果写入（IdempotencyStore.finish）
保存首次结果
将 status=done 与结果 JSON 写入 Redis（TTL 600 秒），Redis 异常时降级写入进程内字典。

4. 占位释放（IdempotencyStore.release）
允许失败重试
执行失败时删除 Redis 或内存中的占位键，使相同幂等 key 的后续请求可以重新获得处理权。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

from app.database.redis.connection import get_redis

logger = logging.getLogger(__name__)

# 幂等结果与占位键的过期时间（秒）
TTL_SECONDS = 600


# 幂等存储实现：Redis 优先，不可用时降级到进程内字典
class IdempotencyStore:
    """幂等存储：begin 占位 / 命中返回，finish 写入最终结果。"""

    # 初始化内存降级存储与线程锁
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._memory: dict[str, tuple[float, str]] = {}

    # 构造按用户隔离的 Redis 键
    @staticmethod
    def _redis_key(key: str, user_id: Any) -> str:
        return f"chat:idem:{user_id}:{key}"

    # 尝试占位：返回已有结果、running 标记，或 None 表示获得处理权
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
                # 先读取是否已有结果或处理中的占位
                raw = client.get(full_key)
                parsed = self._parse(raw, now)
                if parsed is not None:
                    return parsed
                # SET NX EX 原子占位：只有键不存在时才能成功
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

        # 内存降级实现：加锁保证并发安全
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

    # 写入最终结果，供相同 key 的后续请求复用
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

    # 释放 running 占位，允许失败后的请求重试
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

    # 清空进程内占位（测试隔离用）
    def clear(self) -> None:
        """清空进程内占位（测试隔离用）。"""
        with self._lock:
            self._memory.clear()

    # 解析占位/结果 JSON，并校验是否过期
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
        # 超过 TTL 视为过期，允许重新占位
        if at and now - at > TTL_SECONDS:
            return None
        if data.get("status") == "done":
            result = data.get("result")
            return result if isinstance(result, dict) else {}
        return {"status": "running"}


idempotency_store = IdempotencyStore()

__all__ = ["IdempotencyStore", "idempotency_store", "TTL_SECONDS"]
