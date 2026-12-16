"""Agent 任务相关的请求/响应数据结构。

定义任务创建请求、任务输出与任务统计模型。

核心流程：
1. 任务创建请求（TaskCreate）
接收任务参数
支持 title、task_type（默认 chat）、agent_id、conversation_id、agent_name、message、session_id、customer_id、input 字典与 auto_run（默认 True，创建后立即后台执行）。

2. 任务输出模型（TaskOut）
序列化任务记录
开启 from_attributes，输出 id、task_no、agent_id、conversation_id、task_type、title、input、status（默认 pending）、result、error、progress 与起止/创建/更新时间。

3. 任务统计模型（TaskStatsOut）
汇总任务统计
包含 total、按状态计数 by_status、running、pending 与最近任务列表 recent（TaskOut）。

4. 模块导出（__all__）
统一导出模型
通过 __all__ 导出 TaskCreate、TaskOut 与 TaskStatsOut，供任务接口复用。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# 创建任务请求
class TaskCreate(BaseModel):
    """创建任务请求。``auto_run`` 为真时在后台立即执行。"""

    title: str | None = Field(default=None, max_length=255)
    # 任务类型，默认普通对话任务
    task_type: str = Field(default="chat", max_length=64)
    agent_id: int | None = None
    conversation_id: int | None = None
    agent_name: str | None = Field(default=None, max_length=64)
    message: str | None = Field(default=None, description="执行消息")
    session_id: str | None = None
    customer_id: int | None = None
    input: dict[str, Any] = Field(default_factory=dict)
    # 是否创建后立即在后台执行
    auto_run: bool = Field(default=True, description="是否立即后台执行")


# 任务输出
class TaskOut(BaseModel):
    """任务响应结构。"""

    # 支持从 ORM 对象读取属性
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_no: str
    agent_id: int | None = None
    conversation_id: int | None = None
    task_type: str = "chat"
    title: str | None = None
    input: dict[str, Any] | None = None
    # 任务状态：pending/running/succeeded/failed 等
    status: str = "pending"
    result: dict[str, Any] | None = None
    error: str | None = None
    # 任务进度百分比
    progress: int = 0
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


# 任务统计输出
class TaskStatsOut(BaseModel):
    """任务统计结构。"""

    total: int = 0
    by_status: dict[str, int] = Field(default_factory=dict)
    running: int = 0
    pending: int = 0
    recent: list[TaskOut] = Field(default_factory=list)


__all__ = ["TaskCreate", "TaskOut", "TaskStatsOut"]
