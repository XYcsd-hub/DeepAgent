"""技能管理接口：技能列表、详情与重新加载。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.core.exceptions import NotFoundError
from app.core.response import ok
from app.dependencies import StaffUser
from app.services import monitor_service

router = APIRouter(prefix="/skills", tags=["技能管理"])


@router.get("", summary="技能列表")
def list_skills(user: StaffUser) -> dict[str, Any]:
    items = monitor_service.list_skills()
    return ok({"items": items, "total": len(items)})


@router.post("/reload", summary="重新加载技能")
def reload_skills(user: StaffUser) -> dict[str, Any]:
    items = monitor_service.reload_skills()
    return ok({"items": items, "total": len(items)})


@router.get("/match", summary="按问题匹配技能")
def match_skills(
    user: StaffUser,
    q: str = Query(..., min_length=1, description="客户问题"),
    intent: str | None = Query(None, description="可选的意图"),
    top_k: int = Query(3, ge=1, le=10),
) -> dict[str, Any]:
    from app.harness.skill_manager.skill_manager import skill_manager

    items = skill_manager.match(q, intent=intent, top_k=top_k)
    return ok({"query": q, "items": items})


@router.get("/{name}", summary="技能详情")
def get_skill(name: str, user: StaffUser) -> dict[str, Any]:
    skill = monitor_service.get_skill(name)
    if skill is None:
        raise NotFoundError(f"技能不存在: {name}")
    return ok(skill)


__all__ = ["router"]
