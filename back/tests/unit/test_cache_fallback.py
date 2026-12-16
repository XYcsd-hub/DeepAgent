"""缓存层在 Redis 不可用时的内存降级测试。

核心流程：
1. 构造降级缓存（cache fixture）
禁用 Redis 连接
通过 monkeypatch 将 get_redis 替换为返回 None，构造带前缀的 CacheRepository 内存降级实例。

2. 字符串与 JSON 操作（test_string_and_json）
验证内存读写语义
测试 set/get/exists/ttl 以及 set_json/get_json，删除字符串后断言读取为 None。

3. 哈希、列表与集合（test_hash_list_set）
验证复合结构操作
测试 hash_set/hash_get/hash_get_all/hash_delete、max_len 裁剪列表以及 set_add/set_members。

4. 锁与过期（test_lock / test_expiry）
验证互斥锁与 TTL 过期
断言锁令牌、重复获取失败、错误令牌释放失败与正确释放成功，并等待 1.1 秒验证 TTL 到期后键消失。
"""

from __future__ import annotations

import time

import pytest

import importlib

from app.database.redis.cache_repository import CacheRepository

cache_module = importlib.import_module("app.database.redis.cache_repository")


@pytest.fixture()
def cache(monkeypatch) -> CacheRepository:
    monkeypatch.setattr(cache_module, "get_redis", lambda: None)
    return CacheRepository(prefix="test:fallback:")


def test_string_and_json(cache: CacheRepository) -> None:
    assert cache.set("k", "v", ttl=60)
    assert cache.get("k") == "v"
    assert cache.exists("k")
    assert cache.ttl("k") > 0

    cache.set_json("j", {"a": 1})
    assert cache.get_json("j") == {"a": 1}
    assert cache.delete("k") == 0
    assert cache.get("k") is None


def test_hash_list_set(cache: CacheRepository) -> None:
    cache.hash_set("h", {"a": 1}, b=2)
    assert cache.hash_get("h", "a") == 1
    assert cache.hash_get_all("h") == {"a": 1, "b": 2}
    assert cache.hash_delete("h", "a") == 1

    cache.push_list("l", {"x": 1}, max_len=2)
    cache.push_list("l", {"x": 2}, max_len=2)
    cache.push_list("l", {"x": 3}, max_len=2)
    assert cache.get_list("l") == [{"x": 2}, {"x": 3}]

    cache.set_add("s", "a", "b")
    assert cache.set_members("s") == {"a", "b"}


def test_lock(cache: CacheRepository) -> None:
    token = cache.acquire_lock("lock", ttl=30)
    assert token
    assert cache.acquire_lock("lock", ttl=30) is None
    assert cache.release_lock("lock", "wrong") is False
    assert cache.release_lock("lock", token) is True


def test_expiry(cache: CacheRepository) -> None:
    cache.set("short", "v", ttl=1)
    assert cache.get("short") == "v"
    time.sleep(1.1)
    assert cache.get("short") is None
