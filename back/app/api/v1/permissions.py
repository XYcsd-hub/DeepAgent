"""权限接口：角色、权限目录与角色权限维护、审批占位。

RBAC 数据来自 roles / permissions / role_permissions 三张规范表。

核心功能：
1. 角色与权限目录：查询角色列表、角色已有权限与全部权限目录。
2. 角色权限维护：更新指定角色关联的权限集合。
3. 审批管理：查询审批列表，并对审批单执行同意或拒绝操作。

接口分组：
1. 角色权限：GET /permissions/roles、GET/PUT /permissions/roles/{role}/permissions、GET /permissions/permissions
2. 审批：GET /permissions/approvals、POST /permissions/approvals/{approval_no}/approve、POST /permissions/approvals/{approval_no}/reject

核心流程：
1. 权限校验（RoleReader / RoleWriter / ApprovalReader）
RBAC 权限依赖
通过 require_permissions 定义角色读取/写入与审批读取别名，限制接口访问权限。

2. 角色与权限目录（list_roles / get_role_permissions / list_permissions）
目录查询
校验 RoleReader 权限后调用 permission_service.list_roles / get_role_permissions / list_permissions 返回角色、角色权限与权限目录。

3. 角色权限维护（update_role_permissions）
权限集合更新
校验 RoleWriter 权限并解析 RolePermissionsUpdate，调用 permission_service.update_role_permissions 更新角色关联权限。

4. 审批管理（list_approvals / approve / reject）
审批查询与决策
校验 ApprovalReader 权限后调用 list_approvals 按状态过滤；approve/reject 调用 decide_approval 记录通过与拒绝决定及审批人意见。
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

# 角色与权限读取权限依赖
RoleReader = Annotated[User, Depends(require_permissions("system:role:read"))]
# 角色与权限写入权限依赖
RoleWriter = Annotated[User, Depends(require_permissions("system:role:write"))]
# 审批读取与处理权限依赖
ApprovalReader = Annotated[
    User, Depends(require_permissions("system:monitor:read", "ticket:assign"))
]


# 角色列表接口
@router.get("/roles", summary="角色列表")
def list_roles(db: DbSession, user: RoleReader) -> dict[str, Any]:
    return ok(permission_service.list_roles(db))


# 角色权限查询接口
@router.get("/roles/{role}/permissions", summary="角色权限")
def get_role_permissions(
    role: str, db: DbSession, user: RoleReader
) -> dict[str, Any]:
    return ok(permission_service.get_role_permissions(db, role))


# 角色权限更新接口
@router.put("/roles/{role}/permissions", summary="更新角色权限")
def update_role_permissions(
    role: str,
    payload: RolePermissionsUpdate,
    db: DbSession,
    user: RoleWriter,
) -> dict[str, Any]:
    return ok(permission_service.update_role_permissions(db, role, payload))


# 权限目录接口
@router.get("/permissions", summary="权限目录")
def list_permissions(db: DbSession, user: RoleReader) -> dict[str, Any]:
    return ok(permission_service.list_permissions(db))


# 审批列表接口
@router.get("/approvals", summary="审批列表")
def list_approvals(
    user: ApprovalReader,
    status: str | None = Query(default=None, description="审批状态"),
) -> dict[str, Any]:
    # 按状态过滤审批项并附带总数
    items = permission_service.list_approvals(status)
    return ok({"items": items, "total": len(items)})


# 同意审批接口
@router.post("/approvals/{approval_no}/approve", summary="同意审批")
def approve(
    approval_no: str,
    payload: ApprovalDecisionRequest,
    db: DbSession,
    user: ApprovalReader,
) -> dict[str, Any]:
    # 将审批单标记为通过并记录审批人与意见
    result = permission_service.decide_approval(
        db,
        approval_no,
        True,
        decided_by=payload.decided_by,
        comment=payload.comment,
    )
    return ok(result)


# 拒绝审批接口
@router.post("/approvals/{approval_no}/reject", summary="拒绝审批")
def reject(
    approval_no: str,
    payload: ApprovalDecisionRequest,
    db: DbSession,
    user: ApprovalReader,
) -> dict[str, Any]:
    # 将审批单标记为拒绝并记录审批人与意见
    result = permission_service.decide_approval(
        db,
        approval_no,
        False,
        decided_by=payload.decided_by,
        comment=payload.comment,
    )
    return ok(result)


__all__ = ["router"]
