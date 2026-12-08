"""Agent 任务相关的请求/响应数据结构。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TaskCreate(BaseModel):
    """创建任务请求。``auto_run`` 为真时在后台立即执行。"""

    title: str | None = Field(default=None, max_length=255)
    task_type: str = Field(default="chat", max_length=64)
    agent_id: int | None = None
    conversation_id: int | None = None
    agent_name: str | None = Field(default=None, max_length=64)
    message: str | None = Field(default=None, description="执行消息")
    session_id: str | None = None
    customer_id: int | None = None
    input: dict[str, Any] = Field(default_factory=dict)
    auto_run: bool = Field(default=True, description="是否立即后台执行")


class TaskOut(BaseModel):
    """任务响应结构。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    task_no: str
    agent_id: int | None = None
    conversation_id: int | None = None
    task_type: str = "chat"
    title: str | None = None
    input: dict[str, Any] | None = None
    status: str = "pending"
    result: dict[str, Any] | None = None
    error: str | None = None
    progress: int = 0
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TaskStatsOut(BaseModel):
    """任务统计结构。"""

    total: int = 0
    by_status: dict[str, int] = Field(default_factory=dict)
    running: int = 0
    pending: int = 0
    recent: list[TaskOut] = Field(default_factory=list)


__all__ = ["TaskCreate", "TaskOut", "TaskStatsOut"]
