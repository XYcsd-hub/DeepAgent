"""Agent 配置与运行相关的请求/响应数据结构。

定义 Agent 配置的创建/更新/输出模型，以及 Agent 运行请求与状态查询模型。

核心流程：
1. 配置公共字段（AgentConfigBase）
抽取 Agent 配置基础属性
包含 agent_type（默认 supervisor）、description、model、system_prompt、tools、skills、config 与 is_enabled，供创建模型继承复用。

2. 创建与更新模型（AgentConfigCreate / AgentConfigUpdate）
接收配置写入参数
AgentConfigCreate 要求 name 长度 1~64；AgentConfigUpdate 将 name 及各配置字段全部设为可选，用于部分更新。

3. 配置输出模型（AgentConfigOut）
序列化配置记录
开启 from_attributes 从 ORM 对象读取属性，输出 id、名称、模型、工具、技能、启停状态及创建/更新时间。

4. 运行与状态模型（AgentRunRequest / AgentStatusOut）
承载运行请求与状态返回
AgentRunRequest 要求 message 非空并可携带 session_id、conversation_id、customer_id；AgentStatusOut 返回生命周期、运行时与状态字典。

5. 模块导出（__all__）
明确对外模型
通过 __all__ 导出全部配置、运行与状态模型，供 API 层统一引用。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# Agent 配置公共字段
class AgentConfigBase(BaseModel):
    """Agent 配置公共字段。"""

    # Agent 类型，默认 supervisor（调度型）
    agent_type: str = Field(default="supervisor", max_length=32)
    description: str | None = None
    # 使用的模型名称
    model: str | None = Field(default=None, max_length=64)
    system_prompt: str | None = None
    # 绑定的工具名称列表
    tools: list[str] = Field(default_factory=list)
    # 绑定的技能名称列表
    skills: list[str] = Field(default_factory=list)
    # 扩展配置项
    config: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True


# 创建 Agent 配置
class AgentConfigCreate(AgentConfigBase):
    """创建 Agent 配置。"""

    name: str = Field(..., min_length=1, max_length=64)


# 更新 Agent 配置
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


# Agent 配置输出
class AgentConfigOut(BaseModel):
    """Agent 配置响应结构。"""

    # 支持从 ORM 对象读取属性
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


# 运行 Agent 请求
class AgentRunRequest(BaseModel):
    """运行 Agent 的请求。"""

    # 用户提交的任务消息
    message: str = Field(..., min_length=1, description="任务消息")
    session_id: str | None = None
    conversation_id: int | None = None
    customer_id: int | None = None


# Agent 状态输出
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
