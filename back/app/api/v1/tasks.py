"""Agent 任务接口：列表、创建、详情、取消、事件与统计。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.core.response import ok, page_result
from app.dependencies import DbSession, Pagination, StaffUser
from app.schemas.task import TaskCreate
from app.services import task_service

router = APIRouter(prefix="/tasks", tags=["Agent 任务"])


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
    return ok(page_result(items, total, pagination.page, pagination.page_size))


@router.post("", summary="创建任务")
async def create_task(
    payload: TaskCreate, db: DbSession, user: StaffUser
) -> dict[str, Any]:
    return ok(task_service.create_task(db, payload, user))


@router.get("/stats/overview", summary="任务统计概览")
def task_overview(db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(task_service.task_overview(db))


@router.get("/{task_id}", summary="任务详情")
def get_task(task_id: int, db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(task_service.get_task(db, task_id))


@router.post("/{task_id}/cancel", summary="取消任务")
def cancel_task(task_id: int, db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(task_service.cancel_task(db, task_id))


@router.get("/{task_id}/events", summary="任务事件")
def task_events(
    task_id: int,
    db: DbSession,
    user: StaffUser,
    limit: int = Query(default=100, ge=1, le=1000, description="最大条数"),
) -> dict[str, Any]:
    return ok(task_service.task_events(db, task_id, limit=limit))


__all__ = ["router"]
