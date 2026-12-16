"""消息表模型（对应 public.messages）。

记录会话中的每条消息：随所属会话级联删除，message_no 在会话内唯一；
保存发送方类型 sender_type、发送方 ID sender_id、消息角色 role、
消息内容 content、内容类型 content_type（默认 text）及 JSONB 扩展元数据。

核心流程：
1. 表映射（Message）
映射 public.messages
通过 __tablename__ 声明消息表并继承 Base，以 BigInteger 主键映射消息记录。

2. 字段定义（Message.*）
描述会话消息属性
定义随会话级联删除的 conversation_id 外键、会话内 message_no、发送方类型与 ID、消息角色、正文、内容类型及映射到 metadata 列的 JSONB 扩展元数据 extra_metadata。

3. 约束与索引（__table_args__）
保障消息顺序与查询
通过 conversation_id 与 message_no 唯一约束保证同一会话消息序号不重复，并建立会话时间线索引。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base


# 消息表模型
class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        # 同一会话内的消息序号唯一
        UniqueConstraint(
            "conversation_id", "message_no", name="uq_messages_conversation_message_no"
        ),
        # 按会话时间线检索的索引
        Index("ix_messages_conversation_created_at", "conversation_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 所属会话，随会话记录级联删除
    conversation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    # 消息在会话内的顺序号
    message_no: Mapped[int] = mapped_column(Integer, nullable=False)
    # 发送方类型（如 user/customer/agent/system）
    sender_type: Mapped[str] = mapped_column(String(20), nullable=False)
    # 发送方 ID（多态引用，不设外键）
    sender_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # 消息角色（供 LLM 对话使用，如 user/assistant/tool）
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    # 消息正文
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # 内容类型，默认 text
    content_type: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="text"
    )
    # metadata 是 SQLAlchemy 保留属性名，这里映射到数据库列 metadata
    extra_metadata: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
