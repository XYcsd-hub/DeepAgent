"""工单、分配记录与处理日志模型。

对应 public.tickets / ticket_assignments / ticket_logs。

- Ticket：工单主表，ticket_no 唯一，必填关联客户，可关联订单与会话；
  保存标题、描述、工单类型、优先级（默认 normal）、状态（默认 pending）、
  来源、受理人 assignee_id、创建人 created_by 以及解决/关闭时间。
- TicketAssignment：工单分配历史，随工单级联删除，记录原受理人、目标受理人、
  操作人与分配原因。
- TicketLog：工单处理日志，随工单级联删除，记录操作类型、状态变更前后值
  与操作内容。

核心流程：
1. 工单表映射（Ticket）
映射 public.tickets
通过 __tablename__ 声明工单主表并继承 TimestampMixin，记录唯一 ticket_no、必填客户外键、可选订单与会话外键，以及标题、描述、类型、优先级、状态、来源、受理人、创建人与解决/关闭时间。

2. 分配记录表映射（TicketAssignment）
映射 public.ticket_assignments
通过 ticket_id 外键随工单级联删除，记录原受理人、目标受理人、操作人、分配原因与创建时间。

3. 处理日志表映射（TicketLog）
映射 public.ticket_logs
通过 ticket_id 外键随工单级联删除，记录操作人、操作类型、状态变更前后值与操作内容。

4. 约束与索引（__table_args__）
支撑工单流转查询
三张表分别建立工单去重、客户时间线、受理人状态、订单、分配时间线与日志时间线索引，外键按业务采用 RESTRICT 或 SET NULL 策略。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base, TimestampMixin


# 工单表模型
class Ticket(Base, TimestampMixin):
    __tablename__ = "tickets"
    __table_args__ = (
        # 工单编号唯一
        UniqueConstraint("ticket_no", name="uq_tickets_ticket_no"),
        # 按客户时间线、受理人状态、订单检索的索引
        Index("ix_tickets_customer_id_created_at", "customer_id", "created_at"),
        Index("ix_tickets_assignee_status", "assignee_id", "status"),
        Index("ix_tickets_order_id", "order_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 工单业务编号
    ticket_no: Mapped[str] = mapped_column(String(50), nullable=False)
    # 关联客户，存在工单时禁止删除客户
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    # 关联订单，订单删除时置空
    order_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    # 关联会话，会话删除时置空
    conversation_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    # 工单标题
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # 工单描述
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 工单类型
    ticket_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # 优先级，默认 normal
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="normal"
    )
    # 工单状态，默认 pending
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="pending"
    )
    # 工单来源（如 manual/complaint/chat）
    source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # 当前受理人，用户删除时置空
    assignee_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 创建人，用户删除时置空
    created_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 解决时间
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 关闭时间
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


# 工单分配记录表模型
class TicketAssignment(Base):
    __tablename__ = "ticket_assignments"
    __table_args__ = (
        # 按工单分配时间线检索的索引
        Index("ix_ticket_assignments_ticket_created", "ticket_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 所属工单，随工单记录级联删除
    ticket_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    # 原受理人，用户删除时置空
    assigned_from: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 目标受理人，存在分配记录时禁止删除该用户
    assigned_to: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    # 执行分配的操作人，用户删除时置空
    assigned_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 分配原因
    assign_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


# 工单处理日志表模型
class TicketLog(Base):
    __tablename__ = "ticket_logs"
    __table_args__ = (
        # 按工单日志时间线检索的索引
        Index("ix_ticket_logs_ticket_created", "ticket_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 所属工单，随工单记录级联删除
    ticket_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    # 操作人，用户删除时置空
    operator_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 操作类型（如 assign/status_change/note 等）
    operation_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # 变更前状态
    old_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # 变更后状态
    new_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # 操作内容
    operation_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
