"""事件（Event）相关的数据结构。

定义系统事件输出模型与 SSE 事件流消息模型，用于任务、Agent 和工具事件的推送。

核心流程：
1. 系统事件输出（EventOut）
描述事件数据结构
包含可选 id、事件类型 type（默认 system.event）、来源 source（默认 system）、correlation_id、session_id、timestamp 与 payload 字典。

2. 事件扩展兼容（ConfigDict extra allow）
兼容多来源事件
通过 ConfigDict(extra="allow") 允许携带额外字段，以兼容 EventDict 与数据库 Event 行等不同来源的事件结构。

3. SSE 事件流消息（EventStreamMessage）
描述流式推送事件体
定义默认 type 为 message、data 为字典、可选 timestamp 的结构，用于任务、Agent 与工具事件的 SSE 推送。

4. 模块导出（__all__）
统一导出模型
通过 __all__ 导出 EventOut 与 EventStreamMessage，供事件接口与事件流复用。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# 系统事件输出
class EventOut(BaseModel):
    """事件结构（兼容 EventDict 与数据库 Event 行）。"""

    # 允许携带额外字段，兼容不同来源的事件结构
    model_config = ConfigDict(extra="allow")

    id: str | int | None = None
    # 事件类型与来源
    type: str = "system.event"
    source: str = "system"
    # 关联追踪 ID 与会话标识
    correlation_id: str | None = None
    session_id: str | None = None
    timestamp: str | None = None
    # 事件负载数据
    payload: dict[str, Any] = Field(default_factory=dict)


# SSE 事件流消息
class EventStreamMessage(BaseModel):
    """SSE 事件体。"""

    type: str = "message"
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: str | None = None


__all__ = ["EventOut", "EventStreamMessage"]
