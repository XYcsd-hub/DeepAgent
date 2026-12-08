"""健康检查接口：综合健康、存活探针与就绪探针。

综合与就绪检查会实际探测 PostgreSQL / Redis / Milvus；依赖不可用时
返回 ``status=degraded`` 但 HTTP 仍为 200，便于本地无依赖开发。
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings
from app.core.response import ApiResponse, ok
from app.database.milvus.connection import milvus_health
from app.database.postgres.connection import check_database
from app.database.redis.connection import redis_health
from app.schemas.common import HealthComponent, HealthStatus

router = APIRouter(prefix="/health", tags=["健康检查"])


class LiveStatus(BaseModel):
    """存活探针响应。"""

    status: str = "alive"
    version: str
    environment: str
    timestamp: str


def _now_iso() -> str:
    """返回当前 UTC 时间 ISO 字符串。"""
    return datetime.now(timezone.utc).isoformat()


def _components() -> list[HealthComponent]:
    """逐个探测依赖组件并返回组件状态。"""
    db_ok, db_detail = check_database()
    redis_ok, redis_detail = redis_health()
    milvus_ok, milvus_detail = milvus_health()
    return [
        HealthComponent(name="postgres", healthy=db_ok, detail=db_detail),
        HealthComponent(name="redis", healthy=redis_ok, detail=redis_detail),
        HealthComponent(name="milvus", healthy=milvus_ok, detail=milvus_detail),
    ]


@router.get("", response_model=ApiResponse[HealthStatus], summary="综合健康检查")
def health() -> dict:
    """返回服务状态与 postgres/redis/milvus 组件健康情况。"""
    components = _components()
    healthy = all(component.healthy for component in components)
    return ok(
        HealthStatus(
            status="healthy" if healthy else "degraded",
            version=settings.app_version,
            environment=settings.app_env,
            components=components,
            timestamp=_now_iso(),
        )
    )


@router.get("/live", response_model=ApiResponse[LiveStatus], summary="存活探针")
def live() -> dict:
    """仅检查进程是否存活，不探测外部依赖。"""
    return ok(
        LiveStatus(
            status="alive",
            version=settings.app_version,
            environment=settings.app_env,
            timestamp=_now_iso(),
        )
    )


@router.get("/ready", response_model=ApiResponse[HealthStatus], summary="就绪探针")
def ready() -> dict:
    """检查依赖是否就绪；依赖不可用时 status=degraded，HTTP 仍返回 200。"""
    components = _components()
    healthy = all(component.healthy for component in components)
    return ok(
        HealthStatus(
            status="ready" if healthy else "degraded",
            version=settings.app_version,
            environment=settings.app_env,
            components=components,
            timestamp=_now_iso(),
        )
    )
