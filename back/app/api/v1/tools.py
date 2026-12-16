"""工具管理接口：工具清单、详情与执行。

核心功能：
1. 工具清单：按当前用户角色过滤并返回可用工具列表。
2. 工具详情：按名称查询单个工具的定义。
3. 工具执行：校验权限后执行指定工具并返回执行结果。

接口分组：
1. 工具接口：GET /tools、GET /tools/{name}、POST /tools/{name}/execute

核心流程：
1. 工具列表（list_tools）
角色过滤清单
要求 StaffUser 登录态，调用 monitor_service.list_tools(role=user.role) 按角色返回可用工具清单。

2. 工具详情（get_tool）
单条定义查询
调用 monitor_service.get_tool 获取工具定义，不存在时抛出 NotFoundError。

3. 工具执行（execute_tool）
参数校验与执行
接收 ToolExecuteRequest，调用 monitor_service.execute_tool 传入参数、角色与操作人用户名，返回执行结果。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.core.exceptions import NotFoundError
from app.core.response import ok
from app.dependencies import StaffUser
from app.schemas.tool import ToolExecuteRequest
from app.services import monitor_service

router = APIRouter(prefix="/tools", tags=["工具管理"])


# 工具列表接口：按当前用户角色返回可用工具
@router.get("", summary="工具列表")
def list_tools(user: StaffUser) -> dict[str, Any]:
    items = monitor_service.list_tools(role=user.role)
    return ok({"items": items, "total": len(items)})


# 工具详情接口
@router.get("/{name}", summary="工具详情")
def get_tool(name: str, user: StaffUser) -> dict[str, Any]:
    tool = monitor_service.get_tool(name)
    # 工具不存在时返回 404
    if tool is None:
        raise NotFoundError(f"工具不存在: {name}")
    return ok(tool)


# 执行工具接口：传入参数并记录操作人信息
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
