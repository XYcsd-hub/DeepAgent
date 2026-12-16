"""工具（Tool）相关的请求/响应数据结构。

定义工具描述输出、工具执行请求与工具执行结果模型。

核心流程：
1. 工具描述输出（ToolOut）
序列化工具元数据
允许额外字段，包含 name、description、JSON Schema 形式 parameters、permission（默认 tool:execute）、risk_level（默认 low）、tags 与 requires_approval（默认 False）。

2. 工具执行请求（ToolExecuteRequest）
接收调用参数
通过 arguments 字典携带工具调用参数。

3. 工具执行结果（ToolExecuteResult）
返回执行结果
允许额外字段，包含 tool、success、data、error 与执行耗时 duration_ms（毫秒）。

4. 模块导出（__all__）
统一导出模型
通过 __all__ 导出 ToolOut、ToolExecuteRequest 与 ToolExecuteResult，供工具接口复用。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# 工具描述输出
class ToolOut(BaseModel):
    """工具描述结构。"""

    # 允许额外字段以兼容工具扩展属性
    model_config = ConfigDict(extra="allow")

    name: str
    description: str = ""
    # 工具参数定义（JSON Schema）
    parameters: dict[str, Any] = Field(default_factory=dict)
    # 执行所需的权限标识
    permission: str = "tool:execute"
    # 风险等级：low/medium/high
    risk_level: str = "low"
    tags: list[str] = Field(default_factory=list)
    # 是否需要人工审批后才能执行
    requires_approval: bool = False


# 工具执行请求
class ToolExecuteRequest(BaseModel):
    """工具执行请求。"""

    arguments: dict[str, Any] = Field(default_factory=dict, description="工具参数")


# 工具执行结果
class ToolExecuteResult(BaseModel):
    """工具执行结果（标准结构见 tool_result）。"""

    model_config = ConfigDict(extra="allow")

    tool: str = ""
    success: bool = False
    data: Any = None
    error: str | None = None
    # 执行耗时（毫秒）
    duration_ms: float = 0.0


__all__ = ["ToolOut", "ToolExecuteRequest", "ToolExecuteResult"]
