"""事件（Event）相关的数据结构。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EventOut(BaseModel):
    """事件结构（兼容 EventDict 与数据库 Event 行）。"""

    model_config = ConfigDict(extra="allow")

    id: str | int | None = None
    type: str = "system.event"
    source: str = "system"
    correlation_id: str | None = None
    session_id: str | None = None
    timestamp: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class EventStreamMessage(BaseModel):
    """SSE 事件体。"""

    type: str = "message"
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: str | None = None


__all__ = ["EventOut", "EventStreamMessage"]
