"""Redis 连接管理（显式连接池 + 不可用降级）。"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

_pool: Any | None = None
_client: Any | None = None
_init_failed = False


def get_redis() -> Any | None:
    """返回 Redis 客户端；不可用时返回 ``None``，由上层降级到内存实现。"""
    global _pool, _client, _init_failed
    if _client is not None:
        return _client
    if _init_failed:
        return None
    try:
        import redis

        pool = redis.ConnectionPool.from_url(
            settings.effective_redis_url,
            decode_responses=True,
            max_connections=settings.redis_pool_size,
            socket_connect_timeout=settings.redis_connect_timeout,
            socket_timeout=settings.redis_socket_timeout,
            health_check_interval=settings.redis_health_check_interval,
            # 兼容 Redis 3.x / 代理：显式使用 RESP2，避免 HELLO 协商告警
            protocol=2,
        )
        client = redis.Redis(connection_pool=pool)
        client.ping()
        _pool = pool
        _client = client
        logger.info("Redis 连接成功（连接池上限 %s）", settings.redis_pool_size)
    except Exception as exc:  # pragma: no cover - 依赖环境
        _init_failed = True
        logger.warning("Redis 不可用，缓存/短期记忆降级为进程内存储: %s", exc)
    return _client


def redis_health() -> tuple[bool, str]:
    """Redis 健康检查。对外只返回脱敏后的错误类型。"""
    client = get_redis()
    if client is None:
        return False, "redis unavailable"
    try:
        client.ping()
        return True, "ok"
    except Exception as exc:  # pragma: no cover
        logger.warning("Redis 健康检查失败: %s", type(exc).__name__)
        return False, f"redis unhealthy ({type(exc).__name__})"


def close_redis() -> None:
    """关闭客户端并释放连接池；允许下次调用重新初始化。"""
    global _pool, _client, _init_failed
    if _client is not None:
        try:
            _client.close()
        except Exception:  # pragma: no cover
            pass
    if _pool is not None:
        try:
            _pool.disconnect()
        except Exception:  # pragma: no cover
            pass
    _pool = None
    _client = None
    _init_failed = False
