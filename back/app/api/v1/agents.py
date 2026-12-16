"""Agent 管理接口模块：提供 Agent 配置 CRUD、运行触发、状态查询与任务列表。

实现了三个核心功能：
1. 配置管理：Agent 配置的分页列表、创建、详情、更新与删除。
2. 运行调度：触发指定 Agent 执行请求并返回运行结果。
3. 运行观测：查询 Agent 当前状态以及关联任务的分页列表。

接口分组：
1. 配置接口：GET/POST /agents、GET/PUT/DELETE /agents/{agent_id}
2. 运行接口：POST /agents/{agent_id}/run、GET /agents/{agent_id}/status
3. 任务接口：GET /agents/{agent_id}/tasks

核心流程：
1. 配置查询（list_agents / get_agent）
分页与详情读取
校验 StaffUser 登录态后调用 agent_service.list_agents / get_agent，分页返回 Agent 配置或单条详情。

2. 配置维护（create_agent / update_agent / delete_agent）
Agent 配置增删改
解析 AgentConfigCreate / AgentConfigUpdate 请求体，交由 agent_service 对应方法完成创建、更新与删除并返回统一响应。

3. 运行调度（run_agent）
触发 Agent 执行
接收 AgentRunRequest，校验 StaffUser 身份后调用 agent_service.run_agent，异步执行并等待结果后返回。

4. 运行观测（agent_status / agent_tasks）
状态与任务查询
调用 agent_service.agent_status / agent_tasks 查询 Agent 当前状态及关联任务分页列表。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.core.response import ok, page_result
from app.dependencies import DbSession, Pagination, StaffUser
from app.schemas.agent import AgentConfigCreate, AgentConfigUpdate, AgentRunRequest
from app.services import agent_service

router = APIRouter(prefix="/agents", tags=["Agent 管理"])


# Agent 列表接口：支持按类型与启用状态过滤，分页返回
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


# 创建 Agent 配置接口
@router.post("", summary="创建 Agent")
def create_agent(
    payload: AgentConfigCreate, db: DbSession, user: StaffUser
) -> dict[str, Any]:
    return ok(agent_service.create_agent(db, payload))


# 查询 Agent 详情接口
@router.get("/{agent_id}", summary="Agent 详情")
def get_agent(agent_id: int, db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(agent_service.get_agent(db, agent_id))


# 更新 Agent 配置接口
@router.put("/{agent_id}", summary="更新 Agent")
def update_agent(
    agent_id: int, payload: AgentConfigUpdate, db: DbSession, user: StaffUser
) -> dict[str, Any]:
    return ok(agent_service.update_agent(db, agent_id, payload))


# 删除 Agent 配置接口
@router.delete("/{agent_id}", summary="删除 Agent")
def delete_agent(agent_id: int, db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(agent_service.delete_agent(db, agent_id))


# 运行指定 Agent 接口（异步执行，等待结果后返回）
@router.post("/{agent_id}/run", summary="运行 Agent")
async def run_agent(
    agent_id: int, payload: AgentRunRequest, db: DbSession, user: StaffUser
) -> dict[str, Any]:
    return ok(await agent_service.run_agent(db, agent_id, payload, user))


# 查询 Agent 运行状态接口
@router.get("/{agent_id}/status", summary="Agent 状态")
def agent_status(agent_id: int, db: DbSession, user: StaffUser) -> dict[str, Any]:
    return ok(agent_service.agent_status(db, agent_id))


# 查询指定 Agent 的任务分页列表接口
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
