"""RBAC 权限服务：角色、权限与角色权限关系。

核心业务流程：
1. 角色与权限查询：列出全部角色及权限、查询单角色权限明细、返回权限目录。
2. 角色权限更新：整体替换角色的权限关联，并刷新权限管理器缓存。
3. 审批管理：复用进程内/Redis 审批管理器，审批通过时重放一次高风险工具调用。

审批持久化所需的 approvals 表不在项目规范的 24 张表中，因此审批相关
能力在 Agent Harness 阶段重新设计前只返回不可用提示，不虚构数据。

核心流程：
1. 角色权限查询（list_roles / get_role_permissions / list_permissions）
读取 RBAC 数据
列出全部角色及其权限编码，按 role_code 查询角色权限明细，并返回全部权限字典目录。

2. 权限编码解析（_extract_codes）
规范化权限列表
兼容列表或 {"permissions": [...]} 字典格式，去空去重后得到权限编码列表。

3. 角色权限更新（update_role_permissions）
重建权限关联
校验角色与权限编码是否存在，删除原 RolePermission 后按新列表重建关联，并调用 permission_manager.refresh 刷新缓存。

4. 审批处理（list_approvals / decide_approval）
审批与工具重放
通过延迟导入的 approval_manager 查询与决策审批单，审批通过且未执行过时调用 tool_manager.execute(skip_approval=True) 重放一次高风险工具调用。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessError, NotFoundError
from app.database.postgres.models import Permission, Role, RolePermission
from app.schemas.permission import RolePermissionsUpdate

logger = logging.getLogger(__name__)


# 按角色编码查询角色，不存在抛出 NotFoundError
def _role_by_code(db: Session, role_code: str) -> Role:
    role = db.execute(
        select(Role).where(Role.role_code == role_code)
    ).scalar_one_or_none()
    if role is None:
        raise NotFoundError(f"角色不存在: {role_code}")
    return role


# 查询某个角色关联的全部权限
def _permissions_of_role(db: Session, role_id: int) -> list[Permission]:
    stmt = (
        select(Permission)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role_id)
        .order_by(Permission.id)
    )
    return list(db.execute(stmt).scalars().all())


# 返回全部角色及其权限编码
def list_roles(db: Session) -> dict[str, Any]:
    """返回全部角色及其权限。"""
    roles = list(db.execute(select(Role).order_by(Role.id)).scalars().all())
    items = []
    for role in roles:
        permissions = _permissions_of_role(db, role.id)
        items.append(
            {
                "id": role.id,
                "role_code": role.role_code,
                "role_name": role.role_name,
                "description": role.description,
                "permissions": [permission.permission_code for permission in permissions],
                "permission_count": len(permissions),
            }
        )
    return {"items": items, "total": len(items)}


# 返回指定角色的权限明细
def get_role_permissions(db: Session, role_code: str) -> dict[str, Any]:
    """返回指定角色的权限明细。"""
    role = _role_by_code(db, role_code)
    permissions = _permissions_of_role(db, role.id)
    return {
        "role": role.role_code,
        "role_name": role.role_name,
        "description": role.description,
        "permissions": [permission.permission_code for permission in permissions],
        "items": [
            {
                "permission_code": permission.permission_code,
                "permission_name": permission.permission_name,
                "resource": permission.resource,
                "action": permission.action,
            }
            for permission in permissions
        ],
    }


# 从请求体提取权限编码列表并去重、去空
def _extract_codes(payload: RolePermissionsUpdate) -> list[str]:
    # 兼容传列表或传 {"permissions": [...]} 字典两种格式
    if isinstance(payload.permissions, dict):
        raw = payload.permissions.get("permissions", payload.permissions.keys())
    else:
        raw = payload.permissions
    if not isinstance(raw, (list, tuple, set)):
        raise BusinessError("permissions 必须是权限编码列表或包含 permissions 的字典")
    # dict.fromkeys 保序去重
    return list(dict.fromkeys(str(code).strip() for code in raw if str(code).strip()))


# 整体替换指定角色的权限关联，并刷新权限缓存
def update_role_permissions(
    db: Session, role_code: str, payload: RolePermissionsUpdate
) -> dict[str, Any]:
    """整体替换角色权限。"""
    role = _role_by_code(db, role_code)
    codes = _extract_codes(payload)
    permissions = list(
        db.execute(
            select(Permission).where(Permission.permission_code.in_(codes))
        ).scalars()
    )
    found = {permission.permission_code for permission in permissions}
    missing = [code for code in codes if code not in found]
    if missing:
        raise BusinessError(f"权限不存在: {', '.join(missing)}")

    try:
        # 先清空角色原有权限，再按新编码列表重建关联
        db.execute(
            RolePermission.__table__.delete().where(
                RolePermission.role_id == role.id
            )
        )
        for permission in permissions:
            db.add(RolePermission(role_id=role.id, permission_id=permission.id))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise BusinessError("更新角色权限失败：数据冲突") from exc
    try:
        # 刷新运行期权限管理器缓存；刷新失败不影响接口返回
        from app.harness.permission_manager.permission_manager import (
            permission_manager,
        )

        permission_manager.refresh(force=True)
    except Exception as exc:  # pragma: no cover - 权限刷新失败不阻断接口
        logger.warning("刷新权限缓存失败: %s", exc)
    return get_role_permissions(db, role_code)


# 返回全部权限字典目录
def list_permissions(db: Session) -> dict[str, Any]:
    """返回权限目录。"""
    permissions = list(
        db.execute(select(Permission).order_by(Permission.resource, Permission.id))
        .scalars()
        .all()
    )
    items = [
        {
            "permission_code": permission.permission_code,
            "permission_name": permission.permission_name,
            "resource": permission.resource,
            "action": permission.action,
            "description": permission.description,
        }
        for permission in permissions
    ]
    return {"items": items, "total": len(items)}


# ---------------------------------------------------------------------------
# 审批（24 表无 approvals，使用进程内/Redis 审批管理器）
# ---------------------------------------------------------------------------
# 延迟导入审批管理器，避免模块加载期产生依赖
def _approval_manager() -> Any:
    from app.harness.permission_manager.approval_manager import approval_manager

    return approval_manager


# 列出审批单，可按状态过滤；异常时降级返回空列表
def list_approvals(status: str | None = None) -> list[dict[str, Any]]:
    """列出审批单（进程内审批管理器）。"""
    try:
        return list(_approval_manager().list(status))
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("查询审批列表失败: %s", exc)
        return []


# 审批决策：通过时仅重放一次高风险工具调用
def decide_approval(
    db: Session,
    approval_no: str,
    approved: bool,
    *,
    decided_by: str = "human",
    comment: str | None = None,
) -> dict[str, Any]:
    """审批决策（通过/拒绝）；通过时只重放一次高风险工具调用。"""
    try:
        manager = _approval_manager()
        record = manager.decide(
            approval_no,
            approved,
            decided_by=decided_by,
            comment=comment,
        )
        execution: dict[str, Any] | None = None
        # 仅审批通过且尚未执行过时，才重放高风险工具调用（skip_approval=True）
        if approved and not record.get("execution_result"):
            from app.harness.tool_manager.tool_manager import tool_manager

            execution = tool_manager.execute(
                record.get("tool_name") or "",
                record.get("arguments") or {},
                role=record.get("role") or "admin",
                actor=decided_by,
                run_id=record.get("run_id"),
                skip_approval=True,
            )
            record = manager.attach_result(approval_no, execution)
        result: dict[str, Any] = {"approval": record, "execution": execution}
        # 兼容既有前端与测试读取扁平字段（status/tool_name/...）
        result.update(record)
        return result
    except Exception as exc:
        from app.core.exceptions import BusinessError

        raise BusinessError(f"审批操作失败: {exc}") from exc


# 统计角色已分配的权限数量
def role_permission_count(db: Session, role_code: str) -> int:
    role = _role_by_code(db, role_code)
    return int(
        db.execute(
            select(func.count())
            .select_from(RolePermission)
            .where(RolePermission.role_id == role.id)
        ).scalar_one()
    )


__all__ = [
    "list_roles",
    "get_role_permissions",
    "update_role_permissions",
    "list_permissions",
    "list_approvals",
    "decide_approval",
    "role_permission_count",
]
