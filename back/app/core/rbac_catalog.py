"""
RBAC 角色与权限定义模块，主要作用是：统一定义系统有哪些角色、有哪些权限，以及每个角色默认拥有哪些权限。
数据库中的 roles / permissions / role_permissions 以本文件为初始数据；
运行期可由管理员通过权限接口调整，但种子脚本只补齐缺失项，不覆盖已有配置。

核心流程：
1. 数据结构定义（RoleDefinition / PermissionDefinition）
描述角色与权限元数据
使用冻结 dataclass 分别定义角色编码/名称/描述和权限编码/名称/资源/动作/描述。

2. 角色清单声明（ROLE_DEFINITIONS）
定义系统角色
声明 admin、supervisor、agent、ticket_handler、customer 五类角色及其职责描述。

3. 权限清单声明（PERMISSION_DEFINITIONS）
定义权限点
按系统、客户、订单与支付、物流、退款、投诉与工单、知识库、Agent/对话/记忆、沙箱等资源声明权限编码及说明。

4. 默认授权映射（_ALL_CODES / DEFAULT_ROLE_PERMISSIONS）
定义各角色默认权限
提取全部权限编码，为 admin 分配全部权限、supervisor 扣除系统写权限、其余角色按业务范围列出默认权限。

5. 角色与权限编码索引（ROLE_CODES / PERMISSION_CODES）
导出种子数据索引
汇总角色编码元组和权限编码元组，供种子脚本与权限接口补齐数据库初始数据。
"""

from __future__ import annotations

from dataclasses import dataclass

# 角色定义
# @dataclass ：简化类的定义，自动生成初始化方法等常用方法，减少重复代码。
# frozen=True ：表示冻结对象，创建对象后不能修改它的属性。
@dataclass(frozen=True)
class RoleDefinition:
    code: str
    name: str
    description: str

# 权限定义
@dataclass(frozen=True)
class PermissionDefinition:
    code: str
    name: str
    resource: str
    action: str
    description: str = ""

# 角色定义
# 变量类型注解 + 元组 + 数据类对象创建
# : tuple[RoleDefinition, ...]	类型注解，说明变量应该是一个由多个 RoleDefinition 对象组成的元组
ROLE_DEFINITIONS: tuple[RoleDefinition, ...] = (
    RoleDefinition("admin", "系统管理员", "系统全部权限，管理用户、角色、权限与系统配置"),
    RoleDefinition("supervisor", "客服主管", "管理客服业务、工单分配与监控"),
    RoleDefinition("agent", "客服人员", "处理客户咨询、订单、物流、退款、投诉与工单"),
    RoleDefinition("ticket_handler", "工单处理人员", "接收、处理、更新与关闭工单"),
    RoleDefinition("customer", "客户", "使用智能客服并查询自身业务数据"),
)

# 权限定义
# 变量类型注解 + 元组 + 数据类对象创建
# : tuple[PermissionDefinition, ...]	类型注解，说明变量应该是一个由多个 PermissionDefinition 对象组成的元组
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
