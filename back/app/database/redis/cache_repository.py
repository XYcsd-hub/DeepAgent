"""缓存读写：优先 Redis，不可用时使用带 TTL 的进程内缓存。

对外提供字符串、JSON、Hash、List、Set 与分布式锁等常用能力；Redis
异常时自动降级到内存实现，并在日志中保留一次告警，避免业务请求中断。
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from typing import Any

from app.database.redis.connection import get_redis

logger = logging.getLogger(__name__)


class CacheRepository:
    """Redis 常用操作封装。"""

    def __init__(self, prefix: str = "cs:cache:") -> None:
        self.prefix = prefix
        self._memory: dict[str, tuple[float | None, Any]] = {}
        self._memory_lock = threading.RLock()

    # ------------------------------------------------------------------ key
    def _key(self, key: str) -> str:
        return f"{self.prefix}{key}"

    # ------------------------------------------------------------------ 内存降级
    def _mem_now(self) -> float:
        return time.time()

    def _mem_get(self, key: str) -> Any:
        with self._memory_lock:
            item = self._memory.get(key)
            if item is None:
                return None
            expire_at, value = item
            if expire_at is not None and expire_at <= self._mem_now():
                self._memory.pop(key, None)
                return None
            return value

    def _mem_set(self, key: str, value: Any, ttl: int | None = None) -> None:
        expire_at = self._mem_now() + ttl if ttl else None
        with self._memory_lock:
            self._memory[key] = (expire_at, value)

    def _mem_delete(self, *keys: str) -> None:
        with self._memory_lock:
            for key in keys:
                self._memory.pop(key, None)

    # ------------------------------------------------------------------ 字符串
    def set(self, key: str, value: str, ttl: int | None = None) -> bool:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                return bool(client.set(full, value, ex=ttl))
            except Exception as exc:  # pragma: no cover - 依赖环境
                logger.warning("Redis SET 失败，降级内存: %s", exc)
        self._mem_set(full, value, ttl)
        return True

    def get(self, key: str, default: str | None = None) -> str | None:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                value = client.get(full)
                return default if value is None else value
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis GET 失败，降级内存: %s", exc)
        value = self._mem_get(full)
        return default if value is None else value

    def delete(self, *keys: str) -> int:
        full_keys = [self._key(key) for key in keys]
        client = get_redis()
        deleted = 0
        if client is not None and full_keys:
            try:
                deleted = int(client.delete(*full_keys))
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis DEL 失败，降级内存: %s", exc)
        self._mem_delete(*full_keys)
        return deleted

    def exists(self, key: str) -> bool:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                return bool(client.exists(full))
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis EXISTS 失败，降级内存: %s", exc)
        return self._mem_get(full) is not None

    def expire(self, key: str, ttl: int) -> bool:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                return bool(client.expire(full, ttl))
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis EXPIRE 失败，降级内存: %s", exc)
        value = self._mem_get(full)
        if value is None:
            return False
        self._mem_set(full, value, ttl)
        return True

    def ttl(self, key: str) -> int:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                return int(client.ttl(full))
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis TTL 失败，降级内存: %s", exc)
        with self._memory_lock:
            item = self._memory.get(full)
            if item is None:
                return -2
            expire_at, _ = item
            if expire_at is None:
                return -1
            remaining = int(expire_at - self._mem_now())
            return max(remaining, -2)

    def incr(self, key: str, amount: int = 1, ttl: int | None = None) -> int:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                value = int(client.incr(full, amount))
                if ttl:
                    client.expire(full, ttl)
                return value
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis INCR 失败，降级内存: %s", exc)
        current = int(self._mem_get(full) or 0) + amount
        self._mem_set(full, current, ttl)
        return current

    # ------------------------------------------------------------------ JSON
    def set_json(self, key: str, value: Any, ttl: int | None = None) -> bool:
        return self.set(
            key, json.dumps(value, ensure_ascii=False, default=str), ttl=ttl
        )

    def get_json(self, key: str, default: Any = None) -> Any:
        raw = self.get(key)
        if raw is None:
            return default
        try:
            return json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return default

    # ------------------------------------------------------------------ Hash
    def hash_set(
        self,
        key: str,
        mapping: dict[str, Any] | None = None,
        ttl: int | None = None,
        **kwargs: Any,
    ) -> int:
        data = {**(mapping or {}), **kwargs}
        encoded = {field: json.dumps(value, ensure_ascii=False, default=str) for field, value in data.items()}
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                # 兼容 Redis 3.x：逐字段 HSET（多字段 mapping 需要 Redis 4.0+）
                pipe = client.pipeline()
                for field, value in encoded.items():
                    pipe.hset(full, field, value)
                pipe.execute()
                if ttl:
                    client.expire(full, ttl)
                return len(encoded)
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis HSET 失败，降级内存: %s", exc)
        current = dict(self._mem_get(full) or {})
        current.update(data)
        self._mem_set(full, current, ttl)
        return len(data)

    def hash_get(self, key: str, field: str, default: Any = None) -> Any:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                raw = client.hget(full, field)
                return default if raw is None else self._decode(raw)
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis HGET 失败，降级内存: %s", exc)
        data = self._mem_get(full) or {}
        return data.get(field, default)

    def hash_get_all(self, key: str) -> dict[str, Any]:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                raw = client.hgetall(full)
                return {field: self._decode(value) for field, value in raw.items()}
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis HGETALL 失败，降级内存: %s", exc)
        return dict(self._mem_get(full) or {})

    def hash_delete(self, key: str, *fields: str) -> int:
        full = self._key(key)
        client = get_redis()
        if client is not None and fields:
            try:
                return int(client.hdel(full, *fields))
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis HDEL 失败，降级内存: %s", exc)
        current = dict(self._mem_get(full) or {})
        removed = 0
        for field in fields:
            if field in current:
                current.pop(field)
                removed += 1
        self._mem_set(full, current)
        return removed

    # ------------------------------------------------------------------ List
    def push_list(
        self,
        key: str,
        value: Any,
        max_len: int | None = None,
        ttl: int | None = None,
    ) -> int:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                length = int(client.rpush(full, json.dumps(value, ensure_ascii=False, default=str)))
                if max_len:
                    client.ltrim(full, -max_len, -1)
                    length = int(client.llen(full))
                if ttl:
                    client.expire(full, ttl)
                return length
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis RPUSH 失败，降级内存: %s", exc)
        items = list(self._mem_get(full) or [])
        items.append(value)
        if max_len:
            items = items[-max_len:]
        self._mem_set(full, items, ttl)
        return len(items)

    def get_list(self, key: str) -> list[Any]:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                return [self._decode(item) for item in client.lrange(full, 0, -1)]
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis LRANGE 失败，降级内存: %s", exc)
        return list(self._mem_get(full) or [])

    # ------------------------------------------------------------------ Set
    def set_add(self, key: str, *values: Any, ttl: int | None = None) -> int:
        full = self._key(key)
        client = get_redis()
        if client is not None and values:
            try:
                added = int(client.sadd(full, *values))
                if ttl:
                    client.expire(full, ttl)
                return added
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis SADD 失败，降级内存: %s", exc)
        current = set(self._mem_get(full) or set())
        before = len(current)
        current.update(values)
        self._mem_set(full, current, ttl)
        return len(current) - before

    def set_members(self, key: str) -> set[Any]:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                return set(client.smembers(full))
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis SMEMBERS 失败，降级内存: %s", exc)
        return set(self._mem_get(full) or set())

    # ------------------------------------------------------------------ Lock
    def acquire_lock(self, key: str, ttl: int = 30) -> str | None:
        """获取分布式锁，成功返回 token，失败返回 None。"""
        full = self._key(key)
        token = uuid.uuid4().hex
        client = get_redis()
        if client is not None:
            try:
                acquired = client.set(full, token, nx=True, ex=ttl)
                return token if acquired else None
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis 分布式锁失败，降级内存: %s", exc)
        with self._memory_lock:
            current = self._mem_get(full)
            if current is not None:
                return None
            self._mem_set(full, token, ttl)
            return token

    def release_lock(self, key: str, token: str) -> bool:
        """仅释放自己持有的锁。"""
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                if client.get(full) == token:
                    return bool(client.delete(full))
                return False
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis 释放锁失败，降级内存: %s", exc)
        with self._memory_lock:
            if self._mem_get(full) == token:
                self._mem_delete(full)
                return True
            return False

    # ------------------------------------------------------------------ 运维
    def clear_prefix(self, prefix: str | None = None) -> int:
        """清理指定前缀缓存（测试/运维使用）。"""
        target = self._key(prefix) if prefix else self.prefix
        client = get_redis()
        removed = 0
        if client is not None:
            try:
                keys = list(client.scan_iter(match=f"{target}*"))
                if keys:
                    removed = int(client.delete(*keys))
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis 清理缓存失败，降级内存: %s", exc)
        with self._memory_lock:
            memory_keys = [key for key in self._memory if key.startswith(target)]
            for key in memory_keys:
                self._memory.pop(key, None)
        return removed + len(memory_keys)

    @staticmethod
    def _decode(value: Any) -> Any:
        if not isinstance(value, str):
            return value
        try:
            return json.loads(value)
        except (TypeError, json.JSONDecodeError):
            return value


cache_repository = CacheRepository()
