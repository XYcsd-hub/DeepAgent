"""Redis 基础设施集成测试（独立 15 号库）。

核心流程：
1. 测试库配置（test_uses_test_database）
确认独立 15 号库
断言 settings.redis_database 等于 15。

2. 连接健康检查（test_connection_healthy）
验证 Redis 可连接
先通过 _skip_if_unavailable 在不可用时跳过，再获取客户端并断言 ping 成功。

3. 字符串与 JSON 读写（test_string_json_and_ttl）
验证基础缓存与 TTL
写入字符串并校验读取与 TTL，写入 JSON 后校验反序列化，最后删除键并断言不存在。

4. 哈希、列表、集合与分布式锁（test_hash_list_set_lock）
验证多数据结构与锁操作
依次测试 hash 写入读取、定长 list 截断、set 成员、lock 获取/互斥/释放，最后 clear_prefix 清理测试键。
"""

from __future__ import annotations

import uuid

import pytest

from app.core.config import settings
from app.database.redis.cache_repository import cache_repository
from app.database.redis.connection import get_redis, redis_health


def _skip_if_unavailable() -> None:
    if not redis_health()[0]:
        pytest.skip("Redis 不可用")


def test_uses_test_database() -> None:
    assert settings.redis_database == 15


def test_connection_healthy() -> None:
    _skip_if_unavailable()
    client = get_redis()
    assert client is not None
    assert client.ping()


def test_string_json_and_ttl() -> None:
    _skip_if_unavailable()
    key = f"test:{uuid.uuid4().hex}"
    cache_repository.set(key, "v", ttl=60)
    assert cache_repository.get(key) == "v"
    assert cache_repository.ttl(key) > 0
    cache_repository.set_json(f"{key}:json", {"a": 1})
    assert cache_repository.get_json(f"{key}:json") == {"a": 1}
    cache_repository.delete(key, f"{key}:json")
    assert cache_repository.get(key) is None


def test_hash_list_set_lock() -> None:
    _skip_if_unavailable()
    key = f"test:{uuid.uuid4().hex}"
    cache_repository.hash_set(key, {"a": 1}, b=2)
    assert cache_repository.hash_get(key, "a") == 1
    assert cache_repository.hash_get_all(key) == {"a": 1, "b": 2}

    cache_repository.push_list(f"{key}:list", {"n": 1}, max_len=2)
    cache_repository.push_list(f"{key}:list", {"n": 2}, max_len=2)
    cache_repository.push_list(f"{key}:list", {"n": 3}, max_len=2)
    assert cache_repository.get_list(f"{key}:list") == [{"n": 2}, {"n": 3}]

    cache_repository.set_add(f"{key}:set", "a", "b")
    assert cache_repository.set_members(f"{key}:set") == {"a", "b"}

    token = cache_repository.acquire_lock(f"{key}:lock", ttl=30)
    assert token
    assert cache_repository.acquire_lock(f"{key}:lock", ttl=30) is None
    assert cache_repository.release_lock(f"{key}:lock", token)

    cache_repository.clear_prefix(f"{key}")
