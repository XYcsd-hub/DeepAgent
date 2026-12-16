"""
Milvus 连接管理模块（可选依赖，不可用时自动降级）。

实现了三个核心功能：
1. 懒加载客户端：首次调用时创建全局 MilvusClient 并校验连通性。
2. 健康检查：返回 Milvus 是否可用及脱敏后的状态描述。
3. 连接释放：关闭客户端并重置初始化标记，允许重新连接。

核心流程：
1. 懒加载客户端（get_milvus）
按需建立 Milvus 连接
首次调用时读取配置创建 MilvusClient 并校验集合列表；初始化失败后记录标记，后续调用直接返回 None 触发降级。

2. 健康检查（milvus_health）
探测服务可用性
调用 get_milvus 获取客户端并执行 list_collections，返回健康状态布尔值与脱敏后的状态说明。

3. 连接释放（close_milvus）
重置连接状态
关闭全局客户端并清空 _client 与 _init_failed 标记，使下次调用可以重新初始化连接。
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

# 全局客户端实例与初始化失败标记（失败后不再重复尝试连接）
_client: Any | None = None
_init_failed = False


# 获取 Milvus 客户端
def get_milvus() -> Any | None:
    """返回 MilvusClient；未安装 pymilvus 或连接失败时返回 ``None``。"""
    global _client, _init_failed
    # 已有连接直接复用
    if _client is not None:
        return _client
    # 之前初始化失败，直接降级
    if _init_failed:
        return None
    try:
        from pymilvus import MilvusClient

        # 用户名存在时拼接 token 认证信息
        token = (
            f"{settings.milvus_user}:{settings.milvus_password}"
            if settings.milvus_user
            else None
        )
        kwargs: dict[str, Any] = {
            "uri": settings.effective_milvus_uri,
            "db_name": settings.milvus_database,
        }
        if token:
            kwargs["token"] = token
        client = MilvusClient(**kwargs)
        # 通过查询集合列表验证连接真实可用
        client.list_collections()
        _client = client
        logger.info("Milvus 连接成功: %s", settings.effective_milvus_uri)
    except Exception as exc:  # pragma: no cover - 依赖环境
        _init_failed = True
        logger.warning("Milvus 不可用，向量检索将降级为进程内存储: %s", exc)
    return _client


# Milvus 健康检查
def milvus_health() -> tuple[bool, str]:
    """检查 Milvus 连通性，返回 (是否健康, 状态说明)。"""
    client = get_milvus()
    if client is None:
        return False, "milvus unavailable"
    try:
        client.list_collections()
        return True, "ok"
    except Exception as exc:  # pragma: no cover
        logger.warning("Milvus 健康检查失败: %s", type(exc).__name__)
        return False, f"milvus unhealthy ({type(exc).__name__})"


# 关闭 Milvus 连接
def close_milvus() -> None:
    """关闭客户端并重置状态，便于下次重新初始化。"""
    global _client, _init_failed
    if _client is not None:
        try:
            _client.close()
        except Exception:  # pragma: no cover
            pass
    _client = None
    _init_failed = False
