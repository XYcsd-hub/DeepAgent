"""权限与审批相关的请求/响应数据结构。

定义角色信息、角色权限查询/更新，以及人工审批单与审批决定模型。

核心流程：
1. 角色与权限模型（RoleInfo / RolePermissionsOut / RolePermissionsUpdate）
描述角色权限
RoleInfo 包含 role、display_name、description 与 permissions；RolePermissionsOut 允许额外字段并输出 role 与 permissions；RolePermissionsUpdate 的 permissions 支持字典或字符串列表两种形式。

2. 审批单输出（ApprovalOut）
序列化审批记录
开启 from_attributes 并允许额外字段，输出 approval_no、task_id、session_id、agent_name、需审批的 tool_name 与 arguments、reason、risk_level、status 及审批人、决定时间、过期时间等字段。

3. 审批决定请求（ApprovalDecisionRequest）
接收人工审批决定
包含可选 comment 与默认值为 human 的 decided_by（最长 64 字符）。

4. 模块导出（__all__）
统一导出模型
通过 __all__ 导出角色与审批相关的五个模型，供权限与审批接口复用。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# 角色信息
class RoleInfo(BaseModel):
    """角色及其默认权限。"""

    role: str
    # 展示名称与描述
    display_name: str | None = None
    description: str | None = None
    permissions: Any = Field(default_factory=dict)


# 角色权限输出
class RolePermissionsOut(BaseModel):
    """角色权限结构。"""

    # 允许额外字段以兼容权限扩展信息
    model_config = ConfigDict(extra="allow")

    role: str
    permissions: Any = Field(default_factory=dict)


# 更新角色权限请求
class RolePermissionsUpdate(BaseModel):
    """更新角色权限请求：支持权限字典或权限列表。"""

    permissions: dict[str, Any] | list[str] = Field(default_factory=dict)


# 审批单输出
class ApprovalOut(BaseModel):
    """审批单结构。"""

    # 支持 ORM 读取并允许额外字段
    model_config = ConfigDict(from_attributes=True, extra="allow")

    id: int | None = None
    approval_no: str
    task_id: int | None = None
    session_id: str | None = None
    agent_name: str | None = None
    # 需审批的工具名称及参数
    tool_name: str = ""
    arguments: dict[str, Any] | None = None
    reason: str | None = None
    # 风险等级：low/medium/high 等
    risk_level: str = "medium"
    # 审批状态：pending/approved/rejected 等
    status: str = "pending"
    requested_by: str | None = None
    decided_by: str | None = None
    decision_comment: str | None = None
    decided_at: datetime | None = None
    expires_at: datetime | None = None
    created_at: datetime | None = None


# 审批决定请求
class ApprovalDecisionRequest(BaseModel):
    """审批决定请求。"""

    comment: str | None = None
    decided_by: str = Field(default="human", max_length=64)


__all__ = [
    "RoleInfo",
    "RolePermissionsOut",
    "RolePermissionsUpdate",
    "ApprovalOut",
    "ApprovalDecisionRequest",
]
