"""访问策略定义：角色 → 权限模式（支持 ``*`` 通配）。

权限字符串采用 ``资源:动作`` 约定，例如 ``tool:execute``、
``tool:create_refund``、``memory:read``、``ticket:create``。
角色策略中的模式支持 ``*``（全部）、``tool:*``（前缀）以及
``fnmatch`` 风格的通配写法。
"""

from __future__ import annotations

from fnmatch import fnmatchcase

from app.core.constants import Roles

# 默认角色策略：role -> 允许的权限模式列表
DEFAULT_ROLE_POLICIES: dict[str, list[str]] = {
    # 管理员默认放行全部
    Roles.ADMIN: ["*"],
    # 客服主管：业务与监控管理，不能管理用户/角色
    Roles.SUPERVISOR: [
        "*:read",
        "tool:*",
        "skill:*",
        "memory:*",
        "knowledge:*",
        "approval:*",
        "task:*",
        "chat:*",
        "event:read",
        "state:read",
        "lifecycle:read",
        "order:*",
        "refund:*",
        "ticket:*",
        "complaint:*",
        "logistics:*",
        "customer:*",
    ],
    # 客服专员：可使用全部工具与业务能力，但不能管理用户
    Roles.AGENT: [
        "*:read",
        "tool:*",
        "skill:*",
        "memory:*",
        "knowledge:*",
        "approval:*",
        "task:*",
        "chat:*",
        "event:read",
        "state:read",
        "lifecycle:read",
        "order:*",
        "refund:*",
        "ticket:*",
        "complaint:*",
        "logistics:*",
        "customer:*",
    ],
    # 工单处理人员：工单与客户/订单只读
    Roles.TICKET_HANDLER: [
        "ticket:read",
        "ticket:create",
        "ticket:write",
        "ticket:assign",
        "customer:read",
        "order:read",
        "logistics:read",
        "refund:read",
        "refund:create",
        "complaint:read",
        "knowledge:read",
        "event:read",
        "state:read",
        "tool:*",
    ],
    # 客户：只读业务数据 + 咨询/工单/记忆，写操作走人工审批
    Roles.CUSTOMER: [
        "chat:*",
        "tool:read",
        "tool:execute",
        "memory:read",
        "memory:write",
        "knowledge:read",
        "event:read",
        "profile:read",
        "profile:write",
        "order:read",
        "payment:read",
        "refund:read",
        "refund:create",
        "logistics:read",
        "customer:read",
        "complaint:read",
        "complaint:create",
        "ticket:read",
        "ticket:create",
    ],
}

# 角色等级（数值越大权限越高，用于角色管理页展示）
ROLE_LEVELS: dict[str, int] = {
    Roles.ADMIN: 100,
    Roles.SUPERVISOR: 80,
    Roles.AGENT: 50,
    Roles.TICKET_HANDLER: 40,
    Roles.CUSTOMER: 10,
}


def _matches(pattern: str, permission: str) -> bool:
    """判断单个模式是否匹配权限字符串。"""
    if not pattern:
        return False
    if pattern == "*" or pattern == permission:
        return True
    if pattern.endswith(":*"):
        prefix = pattern[:-2]
        return permission == prefix or permission.startswith(f"{prefix}:")
    return fnmatchcase(permission, pattern)


def matches_any(patterns: list[str] | tuple[str, ...], permission: str) -> bool:
    """判断权限是否命中任意模式。"""
    if not permission:
        return False
    return any(_matches(str(pattern), permission) for pattern in patterns or [])


def is_permitted(role: str, permission: str) -> bool:
    """判断角色是否拥有指定权限（admin 默认放行）。"""
    role = str(role or "")
    permission = str(permission or "")
    if role == Roles.ADMIN:
        return True
    if not role or not permission:
        return False
    patterns = DEFAULT_ROLE_POLICIES.get(role)
    if patterns is None:
        return False
    return matches_any(patterns, permission)


def permissions_for(role: str) -> list[str]:
    """返回角色的默认权限模式列表（副本）。"""
    return list(DEFAULT_ROLE_POLICIES.get(str(role or ""), []))


def is_known_role(role: str) -> bool:
    """判断是否为内置角色。"""
    return str(role or "") in DEFAULT_ROLE_POLICIES


def allowed_roles() -> list[str]:
    """返回全部内置角色名。"""
    return list(DEFAULT_ROLE_POLICIES)


__all__ = [
    "DEFAULT_ROLE_POLICIES",
    "ROLE_LEVELS",
    "matches_any",
    "is_permitted",
    "permissions_for",
    "is_known_role",
    "allowed_roles",
]
