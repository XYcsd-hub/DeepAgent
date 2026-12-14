"""RBAC 角色与权限目录（种子数据与默认策略的唯一来源）。

数据库中的 roles / permissions / role_permissions 以本文件为初始数据；
运行期可由管理员通过权限接口调整，但种子脚本只补齐缺失项，不覆盖已有配置。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RoleDefinition:
    code: str
    name: str
    description: str


@dataclass(frozen=True)
class PermissionDefinition:
    code: str
    name: str
    resource: str
    action: str
    description: str = ""


ROLE_DEFINITIONS: tuple[RoleDefinition, ...] = (
    RoleDefinition("admin", "系统管理员", "系统全部权限，管理用户、角色、权限与系统配置"),
    RoleDefinition("supervisor", "客服主管", "管理客服业务、工单分配与监控"),
    RoleDefinition("agent", "客服人员", "处理客户咨询、订单、物流、退款、投诉与工单"),
    RoleDefinition("ticket_handler", "工单处理人员", "接收、处理、更新与关闭工单"),
    RoleDefinition("customer", "客户", "使用智能客服并查询自身业务数据"),
)

PERMISSION_DEFINITIONS: tuple[PermissionDefinition, ...] = (
    # 系统与身份
    PermissionDefinition("system:user:read", "查看用户", "user", "read", "查看系统用户"),
    PermissionDefinition("system:user:write", "管理用户", "user", "write", "创建、修改、删除用户"),
    PermissionDefinition("system:role:read", "查看角色", "role", "read", "查看角色与权限"),
    PermissionDefinition("system:role:write", "管理角色", "role", "write", "调整角色权限"),
    PermissionDefinition("system:monitor:read", "查看监控", "monitor", "read", "查看任务、事件与运行状态"),
    # 客户
    PermissionDefinition("customer:read", "查看客户", "customer", "read", "查询客户资料与会员信息"),
    PermissionDefinition("customer:write", "管理客户", "customer", "write", "修改客户资料与会员信息"),
    # 订单与支付
    PermissionDefinition("order:read", "查看订单", "order", "read", "查询订单与支付信息"),
    PermissionDefinition("order:write", "处理订单", "order", "write", "修改或取消订单"),
    # 物流
    PermissionDefinition("logistics:read", "查看物流", "logistics", "read", "查询物流轨迹与异常"),
    PermissionDefinition("logistics:write", "处理物流", "logistics", "write", "上报物流异常并更新物流状态"),
    # 退款
    PermissionDefinition("refund:read", "查看退款", "refund", "read", "查询退款资格与状态"),
    PermissionDefinition("refund:create", "提交退款申请", "refund", "create", "客户或客服提交退款申请"),
    PermissionDefinition("refund:write", "处理退款", "refund", "write", "提交或处理退款申请"),
    # 投诉与工单
    PermissionDefinition("complaint:read", "查看投诉", "complaint", "read", "查询投诉记录"),
    PermissionDefinition("complaint:create", "创建投诉", "complaint", "create", "客户或客服创建投诉"),
    PermissionDefinition("complaint:write", "处理投诉", "complaint", "write", "创建与分析投诉"),
    PermissionDefinition("ticket:read", "查看工单", "ticket", "read", "查询工单与处理记录"),
    PermissionDefinition("ticket:create", "创建工单", "ticket", "create", "创建工单"),
    PermissionDefinition("ticket:write", "处理工单", "ticket", "write", "更新与关闭工单"),
    PermissionDefinition("ticket:assign", "分配工单", "ticket", "assign", "分配或转派工单"),
    # 知识库
    PermissionDefinition("knowledge:read", "查看知识库", "knowledge", "read", "检索知识库"),
    PermissionDefinition("knowledge:write", "管理知识库", "knowledge", "write", "导入、更新与删除知识"),
    # Agent / 对话 / 记忆
    PermissionDefinition("agent:run", "运行 Agent", "agent", "run", "创建并运行 Agent 任务"),
    PermissionDefinition("chat:use", "使用智能客服", "chat", "use", "发起客服对话"),
    PermissionDefinition("memory:read", "查看记忆", "memory", "read", "查询会话与记忆"),
    PermissionDefinition("memory:write", "管理记忆", "memory", "write", "写入或清理记忆"),
    # 沙箱
    PermissionDefinition(
        "sandbox:execute", "执行沙箱代码", "sandbox", "execute", "在隔离容器中执行 Python 代码"
    ),
    PermissionDefinition(
        "sandbox:workspace",
        "管理工作区文件",
        "sandbox",
        "workspace",
        "读写会话沙箱工作区中的文件",
    ),
)

_ALL_CODES: tuple[str, ...] = tuple(p.code for p in PERMISSION_DEFINITIONS)

DEFAULT_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "admin": _ALL_CODES,
    "supervisor": tuple(
        code
        for code in _ALL_CODES
        if code not in {"system:user:write", "system:role:write"}
    ),
    "agent": (
        "customer:read",
        "customer:write",
        "order:read",
        "order:write",
        "logistics:read",
        "logistics:write",
        "refund:read",
        "refund:create",
        "refund:write",
        "complaint:read",
        "complaint:create",
        "complaint:write",
        "ticket:read",
        "ticket:create",
        "ticket:write",
        "ticket:assign",
        "knowledge:read",
        "agent:run",
        "chat:use",
        "memory:read",
        "memory:write",
        "sandbox:execute",
        "sandbox:workspace",
    ),
    "ticket_handler": (
        "customer:read",
        "order:read",
        "logistics:read",
        "refund:read",
        "refund:create",
        "complaint:read",
        "complaint:create",
        "ticket:read",
        "ticket:create",
        "ticket:write",
        "ticket:assign",
        "knowledge:read",
    ),
    "customer": (
        "order:read",
        "logistics:read",
        "refund:read",
        "refund:create",
        "refund:write",
        "complaint:read",
        "complaint:create",
        "ticket:read",
        "ticket:create",
        "knowledge:read",
        "chat:use",
    ),
}

ROLE_CODES: tuple[str, ...] = tuple(role.code for role in ROLE_DEFINITIONS)
PERMISSION_CODES: tuple[str, ...] = _ALL_CODES
