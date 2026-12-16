"""
访问策略定义：角色 → 权限模式（支持 ``*`` 通配）。

权限字符串采用 ``资源:动作`` 约定，例如 ``tool:execute``、
``tool:create_refund``、``memory:read``、``ticket:create``。
角色策略中的模式支持 ``*``（全部）、``tool:*``（前缀）以及
``fnmatch`` 风格的通配写法。

核心功能：
1. DEFAULT_ROLE_POLICIES：各内置角色的默认权限模式列表（管理员默认放行全部）。
2. ROLE_LEVELS：角色等级数值，用于展示与排序（数值越大权限越高）。
3. _matches() / matches_any()：单个或批量权限模式匹配判断。
4. is_permitted()：判断角色是否拥有指定权限（管理员直接放行）。
5. permissions_for() / is_known_role() / allowed_roles()：角色权限与内置角色查询。

核心流程：
1. 内置策略加载（DEFAULT_ROLE_POLICIES）
初始化角色权限表
按 role → 权限模式列表定义管理员、主管、客服专员、工单处理人员与客户的默认权限。

2. 单模式匹配（_matches）
判断单条权限模式
支持 ``*``、精确相等、``资源:*`` 前缀与 fnmatchcase 通配匹配。

3. 批量匹配判断（matches_any）
判断权限是否命中任意模式
遍历模式列表，任一模式命中即返回 True。

4. 角色授权判定（is_permitted）
综合角色与权限判断
管理员直接放行，空角色/空权限、未知角色直接拒绝，其余按默认策略调用 matches_any 判断。

5. 角色信息查询（permissions_for / is_known_role / allowed_roles）
查询角色权限与内置角色
返回角色默认权限副本、判断是否为内置角色以及列出全部内置角色名。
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


# 判断单个模式是否匹配权限字符串
def _matches(pattern: str, permission: str) -> bool:
    """判断单个模式是否匹配权限字符串。"""
    # 空模式不匹配任何权限
    if not pattern:
        return False
    # 通配全部或完全相等直接命中
    if pattern == "*" or pattern == permission:
        return True
    # 支持 ``资源:*`` 形式的前缀匹配
    if pattern.endswith(":*"):
        prefix = pattern[:-2]
        return permission == prefix or permission.startswith(f"{prefix}:")
    # 其余情况使用 fnmatch 通配匹配
    return fnmatchcase(permission, pattern)


# 判断权限是否命中任意模式
def matches_any(patterns: list[str] | tuple[str, ...], permission: str) -> bool:
    """判断权限是否命中任意模式。"""
    if not permission:
        return False
    # 逐条模式检查，任一命中即返回 True
    return any(_matches(str(pattern), permission) for pattern in patterns or [])


# 判断角色是否拥有指定权限（admin 默认放行）
def is_permitted(role: str, permission: str) -> bool:
    """判断角色是否拥有指定权限（admin 默认放行）。"""
    role = str(role or "")
    permission = str(permission or "")
    # 管理员无条件放行
    if role == Roles.ADMIN:
        return True
    # 角色或权限为空时拒绝
    if not role or not permission:
        return False
    patterns = DEFAULT_ROLE_POLICIES.get(role)
    # 未知角色没有默认策略，直接拒绝
    if patterns is None:
        return False
    return matches_any(patterns, permission)


# 返回角色的默认权限模式列表（副本）
def permissions_for(role: str) -> list[str]:
    """返回角色的默认权限模式列表（副本）。"""
    return list(DEFAULT_ROLE_POLICIES.get(str(role or ""), []))


# 判断是否为内置角色
def is_known_role(role: str) -> bool:
    """判断是否为内置角色。"""
    return str(role or "") in DEFAULT_ROLE_POLICIES


# 返回全部内置角色名
def allowed_roles() -> list[str]:
    """返回全部内置角色名。"""
    return list(DEFAULT_ROLE_POLICIES)


# 对外公开的符号列表
__all__ = [
    "DEFAULT_ROLE_POLICIES",
    "ROLE_LEVELS",
    "matches_any",
    "is_permitted",
    "permissions_for",
    "is_known_role",
    "allowed_roles",
]
