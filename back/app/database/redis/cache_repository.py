"""
缓存读写模块：优先 Redis，不可用时使用带 TTL 的进程内缓存。

对外提供字符串、JSON、Hash、List、Set 与分布式锁等常用能力；Redis
异常时自动降级到内存实现，并在日志中保留一次告警，避免业务请求中断。

实现了六个核心功能：
1. 字符串缓存：set / get / delete / exists / expire / ttl / incr。
2. JSON 缓存：set_json / get_json，自动序列化与反序列化。
3. Hash 缓存：hash_set / hash_get / hash_get_all / hash_delete。
4. List 缓存：push_list / get_list，支持最大长度裁剪。
5. Set 缓存：set_add / set_members。
6. 分布式锁与运维：acquire_lock / release_lock / clear_prefix。

核心流程：
1. 字符串与 JSON 缓存（set / get / delete / exists / expire / ttl / incr / set_json / get_json）
基础键值读写
优先调用 Redis 客户端执行对应命令，异常或未连接时降级到带 TTL 的进程内字典 _memory，并由 RLock 保证线程安全。

2. Hash、List 与 Set 缓存（hash_set / hash_get / hash_get_all / hash_delete / push_list / get_list / set_add / set_members）
结构化数据缓存
利用 Redis Hash、List、Set 命令读写数据，值与字段以 JSON 编码；不可用时在内存字典中模拟读写，并支持列表最大长度裁剪与 TTL。

3. 分布式锁与清理（acquire_lock / release_lock / clear_prefix）
并发控制与运维清理
通过 SET NX 获取带 token 的锁、校验 token 后释放；clear_prefix 遍历匹配前缀的键并同时清理 Redis 与内存降级副本。

4. 内存降级与解码辅助（_key / _mem_get / _mem_set / _mem_delete / _decode）
支撑降级实现
统一拼接缓存前缀，内存读写自动淘汰过期键，_decode 将字符串尝试按 JSON 解码并在失败时原样返回。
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


# Redis 缓存仓库（带进程内降级）
class CacheRepository:
    """Redis 常用操作封装。"""

    # ---- 初始化缓存前缀与内存降级存储
    def __init__(self, prefix: str = "cs:cache:") -> None:
        self.prefix = prefix
        # 内存降级结构：key -> (过期时间戳或 None, 值)
        self._memory: dict[str, tuple[float | None, Any]] = {}
        # RLock 保证多线程下降级缓存读写安全
        self._memory_lock = threading.RLock()

    # ------------------------------------------------------------------ key
    # ---- 拼接缓存前缀
    def _key(self, key: str) -> str:
        return f"{self.prefix}{key}"

    # ------------------------------------------------------------------ 内存降级
    # ---- 获取当前时间戳
    def _mem_now(self) -> float:
        return time.time()

    # ---- 内存读取（自动清理过期键）
    def _mem_get(self, key: str) -> Any:
        with self._memory_lock:
            item = self._memory.get(key)
            if item is None:
                return None
            expire_at, value = item
            # 已过期则删除并返回空
            if expire_at is not None and expire_at <= self._mem_now():
                self._memory.pop(key, None)
                return None
            return value

    # ---- 内存写入（支持 TTL）
    def _mem_set(self, key: str, value: Any, ttl: int | None = None) -> None:
        expire_at = self._mem_now() + ttl if ttl else None
        with self._memory_lock:
            self._memory[key] = (expire_at, value)

    # ---- 内存删除
    def _mem_delete(self, *keys: str) -> None:
        with self._memory_lock:
            for key in keys:
                self._memory.pop(key, None)

    # ------------------------------------------------------------------ 字符串
    # ---- 设置字符串值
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

    # ---- 获取字符串值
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

    # ---- 删除一个或多个键
    def delete(self, *keys: str) -> int:
        """删除指定键，返回删除数量（同时清理内存降级副本）。"""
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

    # ---- 判断键是否存在
    def exists(self, key: str) -> bool:
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                return bool(client.exists(full))
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis EXISTS 失败，降级内存: %s", exc)
        return self._mem_get(full) is not None

    # ---- 设置键过期时间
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

    # ---- 查询剩余过期时间（-1 永不过期，-2 不存在）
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

    # ---- 原子自增
    def incr(self, key: str, amount: int = 1, ttl: int | None = None) -> int:
        """将键的值增加指定数量，可选设置过期时间。"""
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
    # ---- 写入 JSON 数据
    def set_json(self, key: str, value: Any, ttl: int | None = None) -> bool:
        """将对象序列化为 JSON 后写入缓存。"""
        return self.set(
            key, json.dumps(value, ensure_ascii=False, default=str), ttl=ttl
        )

    # ---- 读取 JSON 数据
    def get_json(self, key: str, default: Any = None) -> Any:
        """读取并反序列化 JSON，失败或不存在时返回 default。"""
        raw = self.get(key)
        if raw is None:
            return default
        try:
            return json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return default

    # ------------------------------------------------------------------ Hash
    # ---- 写入 Hash 字段
    def hash_set(
        self,
        key: str,
        mapping: dict[str, Any] | None = None,
        ttl: int | None = None,
        **kwargs: Any,
    ) -> int:
        """写入 Hash 字段，字段值以 JSON 编码保存，返回写入字段数。"""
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

    # ---- 读取单个 Hash 字段
    def hash_get(self, key: str, field: str, default: Any = None) -> Any:
        """读取 Hash 单个字段并解码。"""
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

    # ---- 读取全部 Hash 字段
    def hash_get_all(self, key: str) -> dict[str, Any]:
        """读取 Hash 所有字段并解码为字典。"""
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                raw = client.hgetall(full)
                return {field: self._decode(value) for field, value in raw.items()}
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis HGETALL 失败，降级内存: %s", exc)
        return dict(self._mem_get(full) or {})

    # ---- 删除 Hash 字段
    def hash_delete(self, key: str, *fields: str) -> int:
        """删除 Hash 中指定字段，返回删除数量。"""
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
    # ---- 追加列表元素
    def push_list(
        self,
        key: str,
        value: Any,
        max_len: int | None = None,
        ttl: int | None = None,
    ) -> int:
        """向列表右侧追加元素，可限制最大长度并设置 TTL，返回列表长度。"""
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

    # ---- 读取整个列表
    def get_list(self, key: str) -> list[Any]:
        """读取列表全部元素并解码。"""
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                return [self._decode(item) for item in client.lrange(full, 0, -1)]
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis LRANGE 失败，降级内存: %s", exc)
        return list(self._mem_get(full) or [])

    # ------------------------------------------------------------------ Set
    # ---- 向集合添加元素
    def set_add(self, key: str, *values: Any, ttl: int | None = None) -> int:
        """向集合添加元素，返回新增元素数量。"""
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

    # ---- 获取集合全部成员
    def set_members(self, key: str) -> set[Any]:
        """返回集合所有成员。"""
        full = self._key(key)
        client = get_redis()
        if client is not None:
            try:
                return set(client.smembers(full))
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis SMEMBERS 失败，降级内存: %s", exc)
        return set(self._mem_get(full) or set())

    # ------------------------------------------------------------------ Lock
    # ---- 获取分布式锁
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

    # ---- 释放分布式锁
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
    # ---- 按前缀清理缓存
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

    # ---- 尝试 JSON 解码缓存值
    @staticmethod
    def _decode(value: Any) -> Any:
        """将字符串尝试按 JSON 解码，失败时原样返回。"""
        if not isinstance(value, str):
            return value
        try:
            return json.loads(value)
        except (TypeError, json.JSONDecodeError):
            return value


# 全局缓存仓库实例
cache_repository = CacheRepository()
