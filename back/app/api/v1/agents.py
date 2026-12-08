"""Agent 管理接口：配置 CRUD、运行、状态与任务列表。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.core.response import ok, page_result
from app.dependencies import DbSession, Pagination, StaffUser
from app.schemas.agent import AgentConfigCreate, AgentConfigUpdate, AgentRunRequest
from app.services import agent_service

router = APIRouter(prefix="/agents", tags=["Agent 管理"])


@router.get("", summary="Agent 列表")
def list_agents(
    db: DbSession,
    pagination: Pagination,
    user: StaffUser,
    agent_type: str | None = Query(default=None, description="Agent 类型"),
    is_enabled: bool | None = Query(default=None, description="是否启用"),
) -> Any:
    items, total = agent_service.list_agents(
        db,
        page=pagination.page,
        page_size=pagination.page_size,
        agent_type=agent_type,
        is_enabled=is_enabled,
    )
    return ok(page_result(items, total, pagination.page, pagination.page_size))


@router.post("", summary="创建 Agent")
def create_agent(
    payload: AgentConfigCreate, db: DbSession, user: StaffUser
) -> dict[str, Any]:
    return ok(agent_service.create_agent(db, payload))


@router.get("/{agent_id}", summary="Agent 详情")
def get_agent(agent_id: int, db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(agent_service.get_agent(db, agent_id))


@router.put("/{agent_id}", summary="更新 Agent")
def update_agent(
    agent_id: int, payload: AgentConfigUpdate, db: DbSession, user: StaffUser
) -> dict[str, Any]:
    return ok(agent_service.update_agent(db, agent_id, payload))


@router.delete("/{agent_id}", summary="删除 Agent")
def delete_agent(agent_id: int, db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(agent_service.delete_agent(db, agent_id))


@router.post("/{agent_id}/run", summary="运行 Agent")
async def run_agent(
    agent_id: int, payload: AgentRunRequest, db: DbSession, user: StaffUser
) -> dict[str, Any]:
    return ok(await agent_service.run_agent(db, agent_id, payload, user))


@router.get("/{agent_id}/status", summary="Agent 状态")
def agent_status(agent_id: int, db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(agent_service.agent_status(db, agent_id))


@router.get("/{agent_id}/tasks", summary="Agent 任务列表")
def agent_tasks(
    agent_id: int,
    db: DbSession,
    pagination: Pagination,
    user: StaffUser,
) -> Any:
    items, total = agent_service.agent_tasks(
        db, agent_id, page=pagination.page, page_size=pagination.page_size
    )
    return ok(page_result(items, total, pagination.page, pagination.page_size))


__all__ = ["router"]
