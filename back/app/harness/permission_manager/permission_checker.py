"""
权限检查器：在访问策略之上叠加运行时上下文规则。

上下文规则示例：

* 客户只能操作自己名下的资源（``owner_id`` / ``actor_id`` 不一致则拒绝）；
* 高风险操作对客户角色默认拒绝（需人工审批）；
* 支持显式拒绝列表（``denied_permissions``）。

核心功能：
1. check()：综合角色策略与上下文规则判断是否允许执行，异常时安全拒绝。
2. require()：校验权限，失败时抛出 ForbiddenError。
3. explain()：返回权限判断说明，便于前端展示与排障。

核心流程：
1. 管理员与空权限放行（PermissionChecker.check）
前置快速通过
管理员角色或未指定权限时直接返回 True。

2. 上下文规则拦截（check）
核对运行时约束
检查显式拒绝列表、客户资源归属（owner_id 与 actor_id 不一致拒绝）以及客户高风险操作，命中即拒绝。

3. 角色策略回落（is_permitted）
回落到默认访问策略
通过 access_policy.is_permitted 判断角色是否具备该权限，任意异常均安全返回 False。

4. 强制校验（PermissionChecker.require）
失败抛出异常
调用 check 判断，无权时抛出 ForbiddenError。

5. 权限判断说明（PermissionChecker.explain）
输出诊断信息
返回角色、权限、是否允许及上下文字典，便于前端展示与排障。
"""

from __future__ import annotations

from typing import Any

from app.core.constants import Roles
from app.core.exceptions import ForbiddenError
from app.harness.permission_manager.access_policy import is_permitted

# 高风险等级集合
_HIGH_RISK = ("high", "critical")


# 工具与操作权限检查器
class PermissionChecker:
    """工具与操作权限检查。"""

    # 返回是否允许执行，任何异常都视为拒绝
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
            # 管理员无条件放行；未指定权限时视为通过
            if role == Roles.ADMIN:
                return True
            if not permission:
                return True

            # 显式拒绝列表优先拦截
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

            # 最后回落到角色默认访问策略
            return is_permitted(role, permission)
        except Exception:  # pragma: no cover - 权限判断必须安全失败
            return False

    # 校验权限，失败时抛出 ForbiddenError
    def require(
        self,
        role: str,
        permission: str,
        context: dict[str, Any] | None = None,
    ) -> None:
        """校验权限，失败时抛出 :class:`ForbiddenError`。"""
        if not self.check(role, permission, context):
            raise ForbiddenError(f"角色 {role or 'unknown'} 无权执行: {permission}")

    # 返回权限判断说明（便于前端/排障展示）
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
