"""系统监控接口：运行概览、任务/工具/事件监控、执行日志与性能指标。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.core.response import ok
from app.dependencies import StaffUser
from app.services import monitor_service

router = APIRouter(prefix="/monitor", tags=["系统监控"])


@router.get("/overview", summary="监控总览")
async def overview(user: StaffUser) -> dict[str, Any]:
    return ok(await monitor_service.monitor_overview())


@router.get("/tasks", summary="任务监控")
async def tasks(
    user: StaffUser,
    status: str | None = Query(default=None, description="任务状态"),
    limit: int = Query(default=20, ge=1, le=200, description="返回条数"),
) -> dict[str, Any]:
    return ok(await monitor_service.monitor_tasks(status=status, limit=limit))


@router.get("/tools", summary="工具调用监控")
def tools(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.monitor_tools())


@router.get("/events", summary="事件监控")
def events(
    user: StaffUser,
    event_type: str | None = Query(default=None, description="事件类型"),
    limit: int = Query(default=50, ge=1, le=500, description="返回条数"),
) -> dict[str, Any]:
    return ok(monitor_service.monitor_events(event_type=event_type, limit=limit))


@router.get("/logs", summary="执行日志")
def logs(
    user: StaffUser,
    level: str | None = Query(default=None, description="日志级别过滤，如 ERROR"),
    limit: int = Query(default=200, ge=1, le=2000, description="尾部行数"),
) -> dict[str, Any]:
    return ok(monitor_service.monitor_logs(level=level, limit=limit))


@router.get("/metrics", summary="性能指标")
def metrics(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.monitor_metrics())


@router.get("/exceptions", summary="异常监控")
def exceptions(user: StaffUser) -> dict[str, Any]:
    """近 24 小时失败任务/工具/事件与依赖健康汇总。"""
    return ok(monitor_service.exceptions())


@router.get("/tool-logs", summary="工具执行日志")
def tool_logs(
    user: StaffUser,
    run_id: str | None = Query(default=None, description="运行 ID"),
    tool_name: str | None = Query(default=None, description="工具名称"),
    status: str | None = Query(default=None, description="执行状态"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
) -> dict[str, Any]:
    """分页查询 tool_execution_logs。"""
    return ok(
        monitor_service.tool_logs(
            run_id=run_id,
            tool_name=tool_name,
            status=status,
            page=page,
            page_size=page_size,
        )
    )


__all__ = ["router"]
