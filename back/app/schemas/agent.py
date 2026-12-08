"""Agent 配置与运行相关的请求/响应数据结构。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AgentConfigBase(BaseModel):
    """Agent 配置公共字段。"""

    agent_type: str = Field(default="supervisor", max_length=32)
    description: str | None = None
    model: str | None = Field(default=None, max_length=64)
    system_prompt: str | None = None
    tools: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True


class AgentConfigCreate(AgentConfigBase):
    """创建 Agent 配置。"""

    name: str = Field(..., min_length=1, max_length=64)


class AgentConfigUpdate(BaseModel):
    """更新 Agent 配置（字段均可选）。"""

    name: str | None = Field(default=None, min_length=1, max_length=64)
    agent_type: str | None = Field(default=None, max_length=32)
    description: str | None = None
    model: str | None = Field(default=None, max_length=64)
    system_prompt: str | None = None
    tools: list[str] | None = None
    skills: list[str] | None = None
    config: dict[str, Any] | None = None
    is_enabled: bool | None = None


class AgentConfigOut(BaseModel):
    """Agent 配置响应结构。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    agent_type: str = "supervisor"
    description: str | None = None
    model: str | None = None
    system_prompt: str | None = None
    tools: list[str] | None = None
    skills: list[str] | None = None
    config: dict[str, Any] | None = None
    is_enabled: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AgentRunRequest(BaseModel):
    """运行 Agent 的请求。"""

    message: str = Field(..., min_length=1, description="任务消息")
    session_id: str | None = None
    conversation_id: int | None = None
    customer_id: int | None = None


class AgentStatusOut(BaseModel):
    """Agent 状态（生命周期 + 运行时）。"""

    agent_id: int
    name: str | None = None
    enabled: bool | None = None
    lifecycle: dict[str, Any] | None = None
    runtime: dict[str, Any] | None = None
    state: dict[str, Any] | None = None


__all__ = [
    "AgentConfigBase",
    "AgentConfigCreate",
    "AgentConfigUpdate",
    "AgentConfigOut",
    "AgentRunRequest",
    "AgentStatusOut",
]
