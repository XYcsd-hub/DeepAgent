"""支付表模型（对应 public.payments）。

记录订单的支付流水：payment_no 唯一，必填关联订单 order_id；保存支付方式、
支付金额、支付状态（默认 pending）、支付完成时间 paid_at 以及第三方交易流水号
transaction_no。

核心流程：
1. 表映射（Payment）
映射 public.payments
通过 __tablename__ 声明支付表并继承 Base，以 BigInteger 主键映射支付流水记录。

2. 字段定义（Payment.*）
描述支付流水属性
定义必填订单外键（RESTRICT）、唯一支付单号、支付方式、金额、支付状态、完成时间、第三方交易流水号与创建时间。

3. 约束与索引（__table_args__）
保障支付单唯一与查询
通过 payment_no 唯一约束防止支付单号重复，并为 order_id 建立检索索引。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base


# 支付表模型
class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        # 支付单号唯一
        UniqueConstraint("payment_no", name="uq_payments_payment_no"),
        Index("ix_payments_order_id", "order_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 关联订单，存在支付记录时禁止删除订单
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
    )
    # 支付单号
    payment_no: Mapped[str] = mapped_column(String(50), nullable=False)
    # 支付方式
    payment_method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # 支付金额
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # 支付状态，默认 pending
    payment_status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="pending"
    )
    # 支付完成时间
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 第三方支付交易流水号
    transaction_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
