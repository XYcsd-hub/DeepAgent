"""Milvus 连接管理（可选依赖，不可用时自动降级）。"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

_client: Any | None = None
_init_failed = False


def get_milvus() -> Any | None:
    """返回 MilvusClient；未安装 pymilvus 或连接失败时返回 ``None``。"""
    global _client, _init_failed
    if _client is not None:
        return _client
    if _init_failed:
        return None
    try:
        from pymilvus import MilvusClient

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
        client.list_collections()
        _client = client
        logger.info("Milvus 连接成功: %s", settings.effective_milvus_uri)
    except Exception as exc:  # pragma: no cover - 依赖环境
        _init_failed = True
        logger.warning("Milvus 不可用，向量检索将降级为进程内存储: %s", exc)
    return _client


def milvus_health() -> tuple[bool, str]:
    client = get_milvus()
    if client is None:
        return False, "milvus unavailable"
    try:
        client.list_collections()
        return True, "ok"
    except Exception as exc:  # pragma: no cover
        logger.warning("Milvus 健康检查失败: %s", type(exc).__name__)
        return False, f"milvus unhealthy ({type(exc).__name__})"


def close_milvus() -> None:
    global _client, _init_failed
    if _client is not None:
        try:
            _client.close()
        except Exception:  # pragma: no cover
            pass
    _client = None
    _init_failed = False
