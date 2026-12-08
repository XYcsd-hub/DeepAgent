"""工具管理接口：工具清单、详情与执行。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.core.exceptions import NotFoundError
from app.core.response import ok
from app.dependencies import StaffUser
from app.schemas.tool import ToolExecuteRequest
from app.services import monitor_service

router = APIRouter(prefix="/tools", tags=["工具管理"])


@router.get("", summary="工具列表")
def list_tools(user: StaffUser) -> dict[str, Any]:
    items = monitor_service.list_tools(role=user.role)
    return ok({"items": items, "total": len(items)})


@router.get("/{name}", summary="工具详情")
def get_tool(name: str, user: StaffUser) -> dict[str, Any]:
    tool = monitor_service.get_tool(name)
    if tool is None:
        raise NotFoundError(f"工具不存在: {name}")
    return ok(tool)


@router.post("/{name}/execute", summary="执行工具")
def execute_tool(
    name: str, payload: ToolExecuteRequest, user: StaffUser
) -> dict[str, Any]:
    result = monitor_service.execute_tool(
        name,
        payload.arguments or {},
        role=user.role,
        actor=getattr(user, "username", None),
    )
    return ok(result)


__all__ = ["router"]
