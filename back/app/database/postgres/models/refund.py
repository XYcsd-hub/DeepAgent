"""退款表模型（对应 public.refunds）。

记录订单退款申请与处理结果：refund_no 唯一，必填关联订单与客户；
可关联原支付记录 payment_id；保存退款金额（CHECK 约束必须大于 0）、退款原因、
退款状态（默认 pending）、处理人 processed_by 与处理时间 processed_at。

核心流程：
1. 表映射（Refund）
映射 public.refunds
通过 __tablename__ 声明退款表并继承 Base，以 BigInteger 主键映射退款申请记录。

2. 字段定义（Refund.*）
描述退款业务属性
定义唯一 refund_no、必填订单与客户外键（RESTRICT）、可选支付记录外键、退款金额、原因、状态、处理人、处理时间与创建时间。

3. 约束与索引（__table_args__）
保障退款金额与查询
通过 refund_no 唯一约束防止重复，CHECK 约束保证 refund_amount 大于 0，并为 order_id、customer_id 建立检索索引。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base


# 退款表模型
class Refund(Base):
    __tablename__ = "refunds"
    __table_args__ = (
        # 退款单号唯一
        UniqueConstraint("refund_no", name="uq_refunds_refund_no"),
        # 退款金额必须大于 0
        CheckConstraint("refund_amount > 0", name="ck_refunds_amount_positive"),
        # 按订单、客户检索的索引
        Index("ix_refunds_order_id", "order_id"),
        Index("ix_refunds_customer_id", "customer_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 退款业务编号
    refund_no: Mapped[str] = mapped_column(String(50), nullable=False)
    # 关联订单，存在退款记录时禁止删除订单
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
    )
    # 关联支付记录，支付记录删除时置空
    payment_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("payments.id", ondelete="SET NULL"), nullable=True
    )
    # 退款客户，存在退款记录时禁止删除客户
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    # 退款金额
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # 退款原因
    refund_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 退款状态，默认 pending
    refund_status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="pending"
    )
    # 处理人用户 ID，用户删除时置空
    processed_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 处理完成时间
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
