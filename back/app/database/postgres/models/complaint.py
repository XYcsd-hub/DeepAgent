"""投诉表模型（对应 public.complaints）。

记录客户提交的投诉信息：投诉编号 complaint_no 唯一，必填关联客户 customer_id，
可选关联订单 order_id 与由投诉生成的工单 ticket_id；同时保存投诉类型、内容、
严重程度 severity、处理状态 status（默认 pending）、处理人 handler_id、
处理结论 resolution 与解决时间 resolved_at。时间戳字段由 TimestampMixin 提供。

核心流程：
1. 表映射（Complaint）
映射 public.complaints
通过 __tablename__ 声明投诉表，继承 Base 与 TimestampMixin 获得 ORM 映射与创建/更新时间字段。

2. 字段定义（Complaint.*）
描述投诉业务属性
定义唯一投诉编号 complaint_no、必填客户外键、可选订单与工单外键，以及投诉类型、内容、严重程度、状态、处理人、处理结论与解决时间列。

3. 约束与索引（__table_args__）
保障数据完整性
通过 complaint_no 唯一约束及 customer_id、ticket_id 索引支持投诉去重与按客户、工单查询；外键删除策略按业务分别设置为 RESTRICT 或 SET NULL。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base, TimestampMixin


# 投诉表模型
class Complaint(Base, TimestampMixin):
    __tablename__ = "complaints"
    __table_args__ = (
        # 投诉编号唯一
        UniqueConstraint("complaint_no", name="uq_complaints_complaint_no"),
        # 按客户、关联工单检索的索引
        Index("ix_complaints_customer_id", "customer_id"),
        Index("ix_complaints_ticket_id", "ticket_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 投诉业务编号
    complaint_no: Mapped[str] = mapped_column(String(50), nullable=False)
    # 投诉客户，客户存在关联投诉时禁止删除
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    # 关联订单，订单删除时置空
    order_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    # 关联工单，工单删除时置空
    ticket_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("tickets.id", ondelete="SET NULL"), nullable=True
    )
    # 投诉类型
    complaint_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # 投诉内容
    complaint_content: Mapped[str] = mapped_column(Text, nullable=False)
    # 严重程度
    severity: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # 处理状态，默认 pending
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="pending"
    )
    # 处理人用户 ID，用户删除时置空
    handler_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 处理结论
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 解决时间
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
