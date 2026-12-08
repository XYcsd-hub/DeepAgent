"""权限检查器：在访问策略之上叠加运行时上下文规则。

上下文规则示例：

* 客户只能操作自己名下的资源（``owner_id`` / ``actor_id`` 不一致则拒绝）；
* 高风险操作对客户角色默认拒绝（需人工审批）；
* 支持显式拒绝列表（``denied_permissions``）。
"""

from __future__ import annotations

from typing import Any

from app.core.constants import Roles
from app.core.exceptions import ForbiddenError
from app.harness.permission_manager.access_policy import is_permitted

_HIGH_RISK = ("high", "critical")


class PermissionChecker:
    """工具与操作权限检查。"""

    def check(
        self,
        role: str,
        permission: str,
        context: dict[str, Any] | None = None,
    ) -> bool:
        """返回是否允许执行，任何异常都视为拒绝。"""
        try:
            role = str(role or "")
            permission = str(permission or "")
            context = context or {}
            if role == Roles.ADMIN:
                return True
            if not permission:
                return True

            denied = context.get("denied_permissions") or []
            if permission in denied:
                return False

            # 归属校验：客户不能操作他人资源
            owner_id = context.get("owner_id")
            actor_id = context.get("actor_id")
            if (
                role == Roles.CUSTOMER
                and owner_id is not None
                and actor_id is not None
                and str(owner_id) != str(actor_id)
            ):
                return False

            # 高风险操作客户无权直接执行
            risk_level = str(context.get("risk_level") or "").lower()
            if role == Roles.CUSTOMER and risk_level in _HIGH_RISK:
                return False

            return is_permitted(role, permission)
        except Exception:  # pragma: no cover - 权限判断必须安全失败
            return False

    def require(
        self,
        role: str,
        permission: str,
        context: dict[str, Any] | None = None,
    ) -> None:
        """校验权限，失败时抛出 :class:`ForbiddenError`。"""
        if not self.check(role, permission, context):
            raise ForbiddenError(f"角色 {role or 'unknown'} 无权执行: {permission}")

    def explain(
        self,
        role: str,
        permission: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """返回权限判断说明（便于前端/排障展示）。"""
        allowed = self.check(role, permission, context)
        return {
            "role": role,
            "permission": permission,
            "allowed": allowed,
            "context": dict(context or {}),
        }


# 全局单例
permission_checker = PermissionChecker()
