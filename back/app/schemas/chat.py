"""智能客服对话相关的请求/响应数据结构。

24 表结构：
- conversations：session_id、user_id、customer_id、title、status、channel、
  started_at、ended_at、created_at、updated_at；
- messages：conversation_id、message_no、sender_type、sender_id、role、
  content、content_type、metadata、created_at。
旧字段 conversation_no/summary/extra/last_message_at/tool_calls/tool_call_id/
meta/tokens 已移除；工具调用信息放入 messages.metadata。

核心流程：
1. 对话请求（ChatRequest）
接收用户消息
约束 message 至少 1 个字符，可携带 session_id、conversation_id、customer_id、最长 128 字符的幂等键 idempotency_key 与附加 metadata。

2. 会话创建请求（ConversationCreate）
创建会话记录
支持可选 session_id（最长 100，留空自动生成）、title、来源渠道 channel（默认 web）以及 customer_id、user_id。

3. 会话与消息输出（ConversationOut / MessageOut）
序列化 conversations 与 messages
均开启 from_attributes；MessageOut 通过 validation_alias="extra_metadata" 将 ORM 的 extra_metadata 映射为对外 metadata 字段，并保留 message_no、sender_type、role、content 等字段。

4. 流式事件模型（ChatStreamEvent）
描述 SSE 事件体
定义默认 type 为 message、data 为字典、可选 timestamp 的事件结构，对应流式响应中 data: 后的 JSON。

5. 模块导出（__all__）
统一导出模型
通过 __all__ 导出 ChatRequest、ConversationCreate、ConversationOut、MessageOut 与 ChatStreamEvent。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# 对话请求
class ChatRequest(BaseModel):
    """对话/补全请求：会话标识优先使用 ``conversation_id``。"""

    # 用户本次发送的消息内容
    message: str = Field(..., min_length=1, description="用户消息内容")
    session_id: str | None = Field(default=None, description="会话标识")
    conversation_id: int | None = Field(default=None, description="会话主键")
    customer_id: int | None = Field(default=None, description="客户主键")
    # 幂等键用于防止重复提交导致重复处理
    idempotency_key: str | None = Field(
        None, max_length=128, description="幂等键，600 秒内相同请求复用首次结果"
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="附加元数据")


# 创建会话请求
class ConversationCreate(BaseModel):
    """创建会话请求。"""

    session_id: str | None = Field(None, max_length=100, description="会话标识，留空自动生成")
    title: str | None = Field(default=None, max_length=200, description="会话标题")
    channel: str = Field(default="web", max_length=30, description="来源渠道")
    customer_id: int | None = Field(default=None, description="客户主键")
    user_id: int | None = Field(default=None, description="用户主键")


# 会话输出
class ConversationOut(BaseModel):
    """会话响应结构（conversations）。"""

    # 支持从 ORM 对象读取属性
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


# 消息输出
class MessageOut(BaseModel):
    """消息响应结构（messages）。

    ORM 属性为 ``extra_metadata``，对外序列化为 ``metadata``。
    """

    # 支持 ORM 读取，并允许按字段名或别名填充
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: int
    conversation_id: int
    # 消息在会话内的序号
    message_no: int
    # 发送方类型及发送方 ID
    sender_type: str
    sender_id: int | None = None
    role: str
    content: str
    # 消息内容类型，默认纯文本
    content_type: str = "text"
    # 工具调用等信息存放在 metadata 中（ORM 属性名为 extra_metadata）
    metadata: dict[str, Any] | None = Field(
        None, validation_alias="extra_metadata", serialization_alias="metadata"
    )
    created_at: datetime | None = None


# SSE 流式事件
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
