"""技能管理接口：技能列表、详情与重新加载。

核心功能：
1. 技能列表与详情：查询已加载技能清单，按名称获取单个技能详情。
2. 重新加载：重新扫描并加载技能定义。
3. 技能匹配：根据客户问题与可选意图匹配最相关的技能。

接口分组：
1. 技能接口：GET /skills、POST /skills/reload、GET /skills/match、GET /skills/{name}

核心流程：
1. 技能列表与重载（list_skills / reload_skills）
技能清单维护
要求 StaffUser 登录态，调用 monitor_service.list_skills / reload_skills 返回已加载技能清单或重新扫描后的结果。

2. 技能匹配（match_skills）
按问题匹配技能
校验 StaffUser 后延迟导入 skill_manager，调用 match(q, intent, top_k) 返回相关技能列表。

3. 技能详情（get_skill）
单条技能查询
调用 monitor_service.get_skill 获取技能定义，不存在时抛出 NotFoundError。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.core.exceptions import NotFoundError
from app.core.response import ok
from app.dependencies import StaffUser
from app.services import monitor_service

router = APIRouter(prefix="/skills", tags=["技能管理"])


# 技能列表接口
@router.get("", summary="技能列表")
def list_skills(user: StaffUser) -> dict[str, Any]:
    items = monitor_service.list_skills()
    return ok({"items": items, "total": len(items)})


# 重新加载技能接口
@router.post("/reload", summary="重新加载技能")
def reload_skills(user: StaffUser) -> dict[str, Any]:
    items = monitor_service.reload_skills()
    return ok({"items": items, "total": len(items)})


# 按问题匹配技能接口
@router.get("/match", summary="按问题匹配技能")
def match_skills(
    user: StaffUser,
    q: str = Query(..., min_length=1, description="客户问题"),
    intent: str | None = Query(None, description="可选的意图"),
    top_k: int = Query(3, ge=1, le=10),
) -> dict[str, Any]:
    # 延迟导入技能管理器，按问题文本与意图匹配相关技能
    from app.harness.skill_manager.skill_manager import skill_manager

    items = skill_manager.match(q, intent=intent, top_k=top_k)
    return ok({"query": q, "items": items})


# 技能详情接口
@router.get("/{name}", summary="技能详情")
def get_skill(name: str, user: StaffUser) -> dict[str, Any]:
    skill = monitor_service.get_skill(name)
    # 技能不存在时返回 404
    if skill is None:
        raise NotFoundError(f"技能不存在: {name}")
    return ok(skill)


__all__ = ["router"]
