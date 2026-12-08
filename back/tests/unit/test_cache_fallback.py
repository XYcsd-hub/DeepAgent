"""缓存层在 Redis 不可用时的内存降级测试。"""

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
