"""系统监控接口：运行概览、任务/工具/事件监控、执行日志与性能指标。

核心功能：
1. 运行与任务监控：返回系统监控总览，以及按状态过滤的任务列表。
2. 工具与事件监控：统计工具调用情况，按类型查询最近事件。
3. 日志与指标：读取执行日志（支持级别过滤）与性能指标。
4. 异常与工具日志：汇总近 24 小时失败信息与依赖健康，分页查询工具执行日志。

接口分组：
1. 概览与任务：GET /monitor/overview、GET /monitor/tasks
2. 工具与事件：GET /monitor/tools、GET /monitor/events、GET /monitor/tool-logs
3. 日志与指标：GET /monitor/logs、GET /monitor/metrics、GET /monitor/exceptions

核心流程：
1. 概览与任务监控（overview / tasks）
运行状态汇总
要求 StaffUser 登录态，异步等待 monitor_service.monitor_overview 与 monitor_tasks 返回监控总览及按状态过滤的任务列表。

2. 工具与事件监控（tools / events）
调用与事件统计
调用 monitor_service.monitor_tools 统计工具调用，monitor_events 按类型与条数查询最近事件。

3. 日志与指标（logs / metrics / exceptions）
执行日志与性能信息
分别调用 monitor_service.monitor_logs、monitor_metrics 与 exceptions，返回执行日志、性能指标及近 24 小时异常汇总。

4. 工具执行日志（tool_logs）
分页查询执行记录
接收 run_id、tool_name、status 与分页参数，调用 monitor_service.tool_logs 分页返回工具执行日志。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.core.response import ok
from app.dependencies import StaffUser
from app.services import monitor_service

router = APIRouter(prefix="/monitor", tags=["系统监控"])


# 监控总览接口
@router.get("/overview", summary="监控总览")
async def overview(user: StaffUser) -> dict[str, Any]:
    return ok(await monitor_service.monitor_overview())


# 任务监控接口
@router.get("/tasks", summary="任务监控")
async def tasks(
    user: StaffUser,
    status: str | None = Query(default=None, description="任务状态"),
    limit: int = Query(default=20, ge=1, le=200, description="返回条数"),
) -> dict[str, Any]:
    return ok(await monitor_service.monitor_tasks(status=status, limit=limit))


# 工具调用监控接口
@router.get("/tools", summary="工具调用监控")
def tools(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.monitor_tools())


# 事件监控接口
@router.get("/events", summary="事件监控")
def events(
    user: StaffUser,
    event_type: str | None = Query(default=None, description="事件类型"),
    limit: int = Query(default=50, ge=1, le=500, description="返回条数"),
) -> dict[str, Any]:
    return ok(monitor_service.monitor_events(event_type=event_type, limit=limit))


# 执行日志接口
@router.get("/logs", summary="执行日志")
def logs(
    user: StaffUser,
    level: str | None = Query(default=None, description="日志级别过滤，如 ERROR"),
    limit: int = Query(default=200, ge=1, le=2000, description="尾部行数"),
) -> dict[str, Any]:
    return ok(monitor_service.monitor_logs(level=level, limit=limit))


# 性能指标接口
@router.get("/metrics", summary="性能指标")
def metrics(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.monitor_metrics())


# 异常监控接口
@router.get("/exceptions", summary="异常监控")
def exceptions(user: StaffUser) -> dict[str, Any]:
    """近 24 小时失败任务/工具/事件与依赖健康汇总。"""
    return ok(monitor_service.exceptions())


# 工具执行日志接口：分页查询，可按运行 ID、工具名与状态过滤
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
