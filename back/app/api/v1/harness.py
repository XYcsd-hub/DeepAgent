"""Harness 管理接口模块：只读聚合 Runtime/Lifecycle/Tool/Permission/Memory/Skill/Event/State 快照。

实现了三个核心功能：
1. 总览与分项快照：返回 Harness 总览，以及运行时、生命周期、工具、权限、记忆、技能、事件、状态等只读视图。
2. 状态更新：按 agent_id 写入状态管理器的键值数据。
3. 检查点管理：保存 Agent 状态检查点、按检查点 ID 恢复状态。

接口分组：
1. 快照查询：GET /harness/overview、/runtime、/lifecycle、/tools、/permissions、/memory、/skills、/events、/state
2. 状态维护：PUT /harness/state/{agent_id}
3. 检查点：POST /harness/state/{agent_id}/checkpoint、POST /harness/state/restore/{checkpoint_id}

核心流程：
1. 快照聚合查询（overview / runtime / lifecycle / tools / permissions / memory / skills / events / state）
只读视图读取
要求 StaffUser 登录态，分别调用 monitor_service.harness_* 系列方法返回 Harness 总览及各模块只读快照。

2. 状态更新（update_state）
键值写入状态管理器
接收 StateUpdate 请求体，校验 StaffUser 后延迟导入 state_manager 并调用 update(agent_id, **payload.data) 写入状态。

3. 检查点管理（save_checkpoint / restore_state）
检查点保存与恢复
save_checkpoint 调用 state_manager.save_checkpoint 保存快照；restore_state 调用 state_manager.restore，检查点不存在时抛出 NotFoundError。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.exceptions import NotFoundError
from app.core.response import ok
from app.dependencies import StaffUser
from app.services import monitor_service

router = APIRouter(prefix="/harness", tags=["Harness"])


# 状态更新请求模型
class StateUpdate(BaseModel):
    """状态更新请求：键值写入 state.data。"""

    data: dict[str, Any] = Field(default_factory=dict)


# Harness 总览接口
@router.get("/overview", summary="Harness 总览")
def overview(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_overview())


# 运行时状态快照接口
@router.get("/runtime", summary="运行时状态")
def runtime(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_runtime())


# 生命周期快照接口
@router.get("/lifecycle", summary="生命周期快照")
def lifecycle(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_lifecycle())


# 工具注册表快照接口
@router.get("/tools", summary="工具注册表快照")
def tools(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_tools())


# 权限与审批快照接口
@router.get("/permissions", summary="权限与审批快照")
def permissions(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_permissions())


# 记忆管理器快照接口
@router.get("/memory", summary="记忆管理器快照")
def memory(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_memory())


# 技能快照接口
@router.get("/skills", summary="技能快照")
def skills(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_skills())


# 最近事件列表接口
@router.get("/events", summary="最近事件")
def events(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_events())


# 状态管理器快照接口
@router.get("/state", summary="状态管理器快照")
def state(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_state())


# 更新指定 Agent 状态接口
@router.put("/state/{agent_id}", summary="更新 Agent 状态")
def update_state(
    agent_id: str, payload: StateUpdate, user: StaffUser
) -> dict[str, Any]:
    from app.harness.state_manager.state_manager import state_manager

    return ok(state_manager.update(agent_id, **payload.data))


# 恢复状态检查点接口
@router.post("/state/restore/{checkpoint_id}", summary="恢复状态检查点")
def restore_state(checkpoint_id: str, user: StaffUser) -> dict[str, Any]:
    from app.harness.state_manager.state_manager import state_manager

    state = state_manager.restore(checkpoint_id)
    if state is None:
        raise NotFoundError("检查点不存在")
    return ok(state)


# 保存状态检查点接口
@router.post("/state/{agent_id}/checkpoint", summary="保存状态检查点")
def save_checkpoint(
    agent_id: str, user: StaffUser, label: str | None = None
) -> dict[str, Any]:
    from app.harness.state_manager.state_manager import state_manager

    return ok(state_manager.save_checkpoint(agent_id, label))


__all__ = ["router"]
