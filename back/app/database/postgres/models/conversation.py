"""会话表模型（对应 public.conversations）。

记录用户的一次聊天会话：session_id 唯一标识会话，user_id 必填关联发起用户，
customer_id 可选关联客户；保存会话标题 title、状态 status（默认 active）、
渠道 channel 以及开始/结束时间。时间戳字段由 TimestampMixin 提供。

核心流程：
1. 表映射（Conversation）
映射 public.conversations
通过 __tablename__ 声明会话表，继承 Base 与 TimestampMixin 获得 ORM 映射与时间戳字段。

2. 字段定义（Conversation.*）
描述聊天会话属性
定义唯一 session_id、必填用户外键、可选客户外键、标题、状态、渠道及开始结束时间列。

3. 约束与索引（__table_args__）
保障会话检索
通过 session_id 唯一约束与用户时间线、客户索引支持会话去重和查询。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base, TimestampMixin


# 会话表模型
class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"
    __table_args__ = (
        # 会话标识唯一
        UniqueConstraint("session_id", name="uq_conversations_session_id"),
        # 按用户时间线、客户检索的索引
        Index("ix_conversations_user_id_created_at", "user_id", "created_at"),
        Index("ix_conversations_customer_id", "customer_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 会话业务标识（全局唯一）
    session_id: Mapped[str] = mapped_column(String(100), nullable=False)
    # 发起用户，存在会话时禁止删除该用户
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    # 关联客户，客户删除时置空
    customer_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True
    )
    # 会话标题
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # 会话状态，默认 active
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="active"
    )
    # 会话渠道（如 web/app/phone 等）
    channel: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # 会话开始时间
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 会话结束时间
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
