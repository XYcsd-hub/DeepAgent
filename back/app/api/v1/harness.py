"""Harness 管理接口：只读聚合 Runtime/Lifecycle/Tool/Permission/Memory/Skill/Event/State。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.exceptions import NotFoundError
from app.core.response import ok
from app.dependencies import StaffUser
from app.services import monitor_service

router = APIRouter(prefix="/harness", tags=["Harness"])


class StateUpdate(BaseModel):
    """状态更新请求：键值写入 state.data。"""

    data: dict[str, Any] = Field(default_factory=dict)


@router.get("/overview", summary="Harness 总览")
def overview(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_overview())


@router.get("/runtime", summary="运行时状态")
def runtime(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_runtime())


@router.get("/lifecycle", summary="生命周期快照")
def lifecycle(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_lifecycle())


@router.get("/tools", summary="工具注册表快照")
def tools(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_tools())


@router.get("/permissions", summary="权限与审批快照")
def permissions(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_permissions())


@router.get("/memory", summary="记忆管理器快照")
def memory(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_memory())


@router.get("/skills", summary="技能快照")
def skills(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_skills())


@router.get("/events", summary="最近事件")
def events(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_events())


@router.get("/state", summary="状态管理器快照")
def state(user: StaffUser) -> dict[str, Any]:
    return ok(monitor_service.harness_state())


@router.put("/state/{agent_id}", summary="更新 Agent 状态")
def update_state(
    agent_id: str, payload: StateUpdate, user: StaffUser
) -> dict[str, Any]:
    from app.harness.state_manager.state_manager import state_manager

    return ok(state_manager.update(agent_id, **payload.data))


@router.post("/state/restore/{checkpoint_id}", summary="恢复状态检查点")
def restore_state(checkpoint_id: str, user: StaffUser) -> dict[str, Any]:
    from app.harness.state_manager.state_manager import state_manager

    state = state_manager.restore(checkpoint_id)
    if state is None:
        raise NotFoundError("检查点不存在")
    return ok(state)


@router.post("/state/{agent_id}/checkpoint", summary="保存状态检查点")
def save_checkpoint(
    agent_id: str, user: StaffUser, label: str | None = None
) -> dict[str, Any]:
    from app.harness.state_manager.state_manager import state_manager

    return ok(state_manager.save_checkpoint(agent_id, label))


__all__ = ["router"]
