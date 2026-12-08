"""权限接口：角色、权限目录与角色权限维护、审批占位。

RBAC 数据来自 roles / permissions / role_permissions 三张规范表。
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.core.response import ok
from app.database.postgres.models import User
from app.dependencies import DbSession, require_permissions
from app.schemas.permission import ApprovalDecisionRequest, RolePermissionsUpdate
from app.services import permission_service

router = APIRouter(prefix="/permissions", tags=["权限与审批"])

RoleReader = Annotated[User, Depends(require_permissions("system:role:read"))]
RoleWriter = Annotated[User, Depends(require_permissions("system:role:write"))]
ApprovalReader = Annotated[
    User, Depends(require_permissions("system:monitor:read", "ticket:assign"))
]


@router.get("/roles", summary="角色列表")
def list_roles(db: DbSession, user: RoleReader) -> dict[str, Any]:
    return ok(permission_service.list_roles(db))


@router.get("/roles/{role}/permissions", summary="角色权限")
def get_role_permissions(
    role: str, db: DbSession, user: RoleReader
) -> dict[str, Any]:
    return ok(permission_service.get_role_permissions(db, role))


@router.put("/roles/{role}/permissions", summary="更新角色权限")
def update_role_permissions(
    role: str,
    payload: RolePermissionsUpdate,
    db: DbSession,
    user: RoleWriter,
) -> dict[str, Any]:
    return ok(permission_service.update_role_permissions(db, role, payload))


@router.get("/permissions", summary="权限目录")
def list_permissions(db: DbSession, user: RoleReader) -> dict[str, Any]:
    return ok(permission_service.list_permissions(db))


@router.get("/approvals", summary="审批列表")
def list_approvals(
    user: ApprovalReader,
    status: str | None = Query(default=None, description="审批状态"),
) -> dict[str, Any]:
    items = permission_service.list_approvals(status)
    return ok({"items": items, "total": len(items)})


@router.post("/approvals/{approval_no}/approve", summary="同意审批")
def approve(
    approval_no: str,
    payload: ApprovalDecisionRequest,
    db: DbSession,
    user: ApprovalReader,
) -> dict[str, Any]:
    result = permission_service.decide_approval(
        db,
        approval_no,
        True,
        decided_by=payload.decided_by,
        comment=payload.comment,
    )
    return ok(result)


@router.post("/approvals/{approval_no}/reject", summary="拒绝审批")
def reject(
    approval_no: str,
    payload: ApprovalDecisionRequest,
    db: DbSession,
    user: ApprovalReader,
) -> dict[str, Any]:
    result = permission_service.decide_approval(
        db,
        approval_no,
        False,
        decided_by=payload.decided_by,
        comment=payload.comment,
    )
    return ok(result)


__all__ = ["router"]
