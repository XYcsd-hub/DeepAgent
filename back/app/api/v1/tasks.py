"""Agent 任务接口：列表、创建、详情、取消、事件与统计。

核心功能：
1. 任务查询：分页查询任务列表、按 ID 查看任务详情与任务事件。
2. 任务操作：创建任务与取消任务。
3. 任务统计：查询任务状态等统计概览。

接口分组：
1. 任务接口：GET/POST /tasks、GET /tasks/{task_id}、POST /tasks/{task_id}/cancel
2. 统计与事件：GET /tasks/stats/overview、GET /tasks/{task_id}/events

核心流程：
1. 任务列表查询（list_tasks）
多条件分页过滤
依赖 StaffUser 与 Pagination，调用 task_service.list_tasks 按状态、Agent、会话与任务类型过滤并分页返回。

2. 任务创建与取消（create_task / cancel_task）
任务生命周期操作
校验 StaffUser 后调用 task_service.create_task 创建任务或 cancel_task 取消指定任务。

3. 详情与事件查询（get_task / task_events）
任务信息读取
调用 task_service.get_task 返回任务详情，task_events 按 limit 限制返回任务关联事件列表。

4. 统计概览（task_overview）
任务状态统计
调用 task_service.task_overview 返回任务状态等统计概览数据。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.core.response import ok, page_result
from app.dependencies import DbSession, Pagination, StaffUser
from app.schemas.task import TaskCreate
from app.services import task_service

router = APIRouter(prefix="/tasks", tags=["Agent 任务"])


# 任务列表接口：支持按状态、Agent、会话与任务类型过滤
@router.get("", summary="任务列表")
def list_tasks(
    db: DbSession,
    pagination: Pagination,
    user: StaffUser,
    status: str | None = Query(default=None, description="任务状态"),
    agent_id: int | None = Query(default=None, description="Agent 主键"),
    conversation_id: int | None = Query(default=None, description="会话主键"),
    task_type: str | None = Query(default=None, description="任务类型"),
) -> Any:
    items, total = task_service.list_tasks(
        db,
        page=pagination.page,
        page_size=pagination.page_size,
        status=status,
        agent_id=agent_id,
        conversation_id=conversation_id,
        task_type=task_type,
    )
    # 组装分页结果
    return ok(page_result(items, total, pagination.page, pagination.page_size))


# 创建任务接口
@router.post("", summary="创建任务")
async def create_task(
    payload: TaskCreate, db: DbSession, user: StaffUser
) -> dict[str, Any]:
    return ok(task_service.create_task(db, payload, user))


# 任务统计概览接口
@router.get("/stats/overview", summary="任务统计概览")
def task_overview(db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(task_service.task_overview(db))


# 任务详情接口
@router.get("/{task_id}", summary="任务详情")
def get_task(task_id: int, db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(task_service.get_task(db, task_id))


# 取消任务接口
@router.post("/{task_id}/cancel", summary="取消任务")
def cancel_task(task_id: int, db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(task_service.cancel_task(db, task_id))


# 任务事件接口
@router.get("/{task_id}/events", summary="任务事件")
def task_events(
    task_id: int,
    db: DbSession,
    user: StaffUser,
    limit: int = Query(default=100, ge=1, le=1000, description="最大条数"),
) -> dict[str, Any]:
    return ok(task_service.task_events(db, task_id, limit=limit))


__all__ = ["router"]
