"""权限与审批相关的请求/响应数据结构。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RoleInfo(BaseModel):
    """角色及其默认权限。"""

    role: str
    display_name: str | None = None
    description: str | None = None
    permissions: Any = Field(default_factory=dict)


class RolePermissionsOut(BaseModel):
    """角色权限结构。"""

    model_config = ConfigDict(extra="allow")

    role: str
    permissions: Any = Field(default_factory=dict)


class RolePermissionsUpdate(BaseModel):
    """更新角色权限请求：支持权限字典或权限列表。"""

    permissions: dict[str, Any] | list[str] = Field(default_factory=dict)


class ApprovalOut(BaseModel):
    """审批单结构。"""

    model_config = ConfigDict(from_attributes=True, extra="allow")

    id: int | None = None
    approval_no: str
    task_id: int | None = None
    session_id: str | None = None
    agent_name: str | None = None
    tool_name: str = ""
    arguments: dict[str, Any] | None = None
    reason: str | None = None
    risk_level: str = "medium"
    status: str = "pending"
    requested_by: str | None = None
    decided_by: str | None = None
    decision_comment: str | None = None
    decided_at: datetime | None = None
    expires_at: datetime | None = None
    created_at: datetime | None = None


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
