"""工具（Tool）相关的请求/响应数据结构。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ToolOut(BaseModel):
    """工具描述结构。"""

    model_config = ConfigDict(extra="allow")

    name: str
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)
    permission: str = "tool:execute"
    risk_level: str = "low"
    tags: list[str] = Field(default_factory=list)
    requires_approval: bool = False


class ToolExecuteRequest(BaseModel):
    """工具执行请求。"""

    arguments: dict[str, Any] = Field(default_factory=dict, description="工具参数")


class ToolExecuteResult(BaseModel):
    """工具执行结果（标准结构见 tool_result）。"""

    model_config = ConfigDict(extra="allow")

    tool: str = ""
    success: bool = False
    data: Any = None
    error: str | None = None
    duration_ms: float = 0.0


__all__ = ["ToolOut", "ToolExecuteRequest", "ToolExecuteResult"]
