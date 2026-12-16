"""
Redis 连接管理模块（显式连接池 + 不可用降级）。

实现了三个核心功能：
1. 懒加载连接：首次调用时创建连接池与客户端，并通过 ping 校验可用性。
2. 健康检查：返回 Redis 是否可用及脱敏后的状态描述。
3. 连接释放：关闭客户端、断开连接池并重置初始化状态。

核心流程：
1. 懒加载连接（get_redis）
按需建立 Redis 连接
首次调用时读取配置创建显式 ConnectionPool 与 Redis 客户端并执行 ping 校验；失败后置位 _init_failed，后续调用直接返回 None 触发降级。

2. 健康检查（redis_health）
探测 Redis 可用性
调用 get_redis 获取客户端并执行 ping，返回健康状态布尔值与脱敏后的状态说明。

3. 连接释放（close_redis）
关闭资源并重置状态
关闭客户端、断开连接池并重置 _pool、_client 与 _init_failed，允许下次调用重新初始化。
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

# 全局连接池、客户端实例与初始化失败标记
_pool: Any | None = None
_client: Any | None = None
_init_failed = False


# 获取 Redis 客户端
def get_redis() -> Any | None:
    """返回 Redis 客户端；不可用时返回 ``None``，由上层降级到内存实现。"""
    global _pool, _client, _init_failed
    # 已有连接直接复用
    if _client is not None:
        return _client
    # 之前初始化失败，直接降级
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
        # ping 校验连接真实可用
        client.ping()
        _pool = pool
        _client = client
        logger.info("Redis 连接成功（连接池上限 %s）", settings.redis_pool_size)
    except Exception as exc:  # pragma: no cover - 依赖环境
        _init_failed = True
        logger.warning("Redis 不可用，缓存/短期记忆降级为进程内存储: %s", exc)
    return _client


# Redis 健康检查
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


# 关闭 Redis 连接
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
