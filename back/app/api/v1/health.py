"""健康检查接口模块：提供综合健康、存活探针与就绪探针。

实现了三个核心功能：
1. 组件探测：逐个探测 PostgreSQL / Redis / Milvus，汇总各组件健康状态与详情。
2. 综合健康检查：返回整体 status（healthy/degraded）、版本、环境与组件明细。
3. 探针接口：存活探针仅检查进程存活；就绪探针检查依赖是否就绪。

接口分组：
1. 综合检查：GET /health
2. 存活探针：GET /health/live
3. 就绪探针：GET /health/ready

综合与就绪检查会实际探测 PostgreSQL / Redis / Milvus；依赖不可用时
返回 ``status=degraded`` 但 HTTP 仍为 200，便于本地无依赖开发。

核心流程：
1. 组件探测（_components）
依赖健康检查
调用 check_database、redis_health、milvus_health 分别探测 PostgreSQL / Redis / Milvus，汇总为 HealthComponent 列表。

2. 综合健康检查（health）
整体状态汇总
调用 _components 探测全部组件，全部健康时 status=healthy，否则 degraded，并附带版本、环境与 UTC 时间戳返回。

3. 存活探针（live）
进程存活检查
不探测外部依赖，直接基于 settings 返回 status=alive、版本、环境与时间戳。

4. 就绪探针（ready）
依赖就绪检查
调用 _components 探测依赖，全部健康时返回 status=ready，否则 degraded，HTTP 仍保持 200 返回。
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


# 存活探针响应模型
class LiveStatus(BaseModel):
    """存活探针响应。"""

    status: str = "alive"
    version: str
    environment: str
    timestamp: str


# 获取当前 UTC 时间 ISO 字符串
def _now_iso() -> str:
    """返回当前 UTC 时间 ISO 字符串。"""
    return datetime.now(timezone.utc).isoformat()


# 探测所有依赖组件并返回组件健康列表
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


# 综合健康检查接口
@router.get("", response_model=ApiResponse[HealthStatus], summary="综合健康检查")
def health() -> dict:
    """返回服务状态与 postgres/redis/milvus 组件健康情况。"""
    components = _components()
    # 所有组件都健康才标记 healthy，否则标记 degraded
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


# 存活探针接口：不依赖任何外部组件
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


# 就绪探针接口：依赖不可用时返回 degraded 但 HTTP 仍为 200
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
