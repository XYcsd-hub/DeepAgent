"""智能客服对话相关的请求/响应数据结构。

24 表结构：
- conversations：session_id、user_id、customer_id、title、status、channel、
  started_at、ended_at、created_at、updated_at；
- messages：conversation_id、message_no、sender_type、sender_id、role、
  content、content_type、metadata、created_at。
旧字段 conversation_no/summary/extra/last_message_at/tool_calls/tool_call_id/
meta/tokens 已移除；工具调用信息放入 messages.metadata。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):
    """对话/补全请求：会话标识优先使用 ``conversation_id``。"""

    message: str = Field(..., min_length=1, description="用户消息内容")
    session_id: str | None = Field(default=None, description="会话标识")
    conversation_id: int | None = Field(default=None, description="会话主键")
    customer_id: int | None = Field(default=None, description="客户主键")
    idempotency_key: str | None = Field(
        None, max_length=128, description="幂等键，600 秒内相同请求复用首次结果"
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="附加元数据")


class ConversationCreate(BaseModel):
    """创建会话请求。"""

    session_id: str | None = Field(None, max_length=100, description="会话标识，留空自动生成")
    title: str | None = Field(default=None, max_length=200, description="会话标题")
    channel: str = Field(default="web", max_length=30, description="来源渠道")
    customer_id: int | None = Field(default=None, description="客户主键")
    user_id: int | None = Field(default=None, description="用户主键")


class ConversationOut(BaseModel):
    """会话响应结构（conversations）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: str
    user_id: int
    customer_id: int | None = None
    title: str | None = None
    status: str = "active"
    channel: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MessageOut(BaseModel):
    """消息响应结构（messages）。

    ORM 属性为 ``extra_metadata``，对外序列化为 ``metadata``。
    """

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: int
    conversation_id: int
    message_no: int
    sender_type: str
    sender_id: int | None = None
    role: str
    content: str
    content_type: str = "text"
    metadata: dict[str, Any] | None = Field(
        None, validation_alias="extra_metadata", serialization_alias="metadata"
    )
    created_at: datetime | None = None


class ChatStreamEvent(BaseModel):
    """SSE 事件体（``data:`` 后的 JSON）。"""

    type: str = "message"
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: str | None = None


__all__ = [
    "ChatRequest",
    "ConversationCreate",
    "ConversationOut",
    "MessageOut",
    "ChatStreamEvent",
]
