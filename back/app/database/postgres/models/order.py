"""订单与订单明细表模型（对应 public.orders / order_items）。

- Order：订单主表，order_no 唯一，必填关联客户 customer_id；保存订单总额、
  优惠金额、应付金额、实付金额（均约束非负）、订单状态（默认 pending）、
  支付状态（默认 unpaid）、收货地址与备注。
- OrderItem：订单明细，随订单级联删除；保存商品名称/编码、数量（>0）、
  单价与行小计（均非负）。

核心流程：
1. 订单表映射（Order）
映射 public.orders
通过 __tablename__ 声明订单主表并继承 TimestampMixin，记录唯一 order_no、必填客户外键、金额字段、订单与支付状态、收货地址与备注。

2. 订单明细表映射（OrderItem）
映射 public.order_items
通过 order_id 外键随订单级联删除，记录商品名称、编码、数量、单价、行小计与创建时间。

3. 约束与索引（__table_args__）
保障金额与明细合法性
订单表用 CHECK 约束保证各项金额非负并建立客户时间线与订单状态索引；明细表用 CHECK 约束保证数量大于 0、单价与小计非负，并建立订单索引。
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
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base, TimestampMixin


# 订单表模型
class Order(Base, TimestampMixin):
    __tablename__ = "orders"
    __table_args__ = (
        # 订单编号唯一
        UniqueConstraint("order_no", name="uq_orders_order_no"),
        # 金额字段非负约束
        CheckConstraint("total_amount >= 0", name="ck_orders_total_nonnegative"),
        CheckConstraint("discount_amount >= 0", name="ck_orders_discount_nonnegative"),
        CheckConstraint("payable_amount >= 0", name="ck_orders_payable_nonnegative"),
        CheckConstraint("paid_amount >= 0", name="ck_orders_paid_nonnegative"),
        # 按客户时间线、订单状态检索的索引
        Index("ix_orders_customer_id_created_at", "customer_id", "created_at"),
        Index("ix_orders_order_status", "order_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 订单业务编号
    order_no: Mapped[str] = mapped_column(String(50), nullable=False)
    # 下单客户，存在订单时禁止删除客户
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    # 订单总额
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # 优惠金额
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default="0"
    )
    # 应付金额
    payable_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # 已付金额
    paid_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default="0"
    )
    # 订单状态，默认 pending
    order_status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="pending"
    )
    # 支付状态，默认 unpaid
    payment_status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="unpaid"
    )
    # 收货地址
    shipping_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    remark: Mapped[str | None] = mapped_column(Text, nullable=True)


# 订单明细表模型
class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        # 数量必须为正，单价与小计非负
        CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="ck_order_items_price_nonnegative"),
        CheckConstraint("subtotal >= 0", name="ck_order_items_subtotal_nonnegative"),
        Index("ix_order_items_order_id", "order_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 所属订单，随订单记录级联删除
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    # 商品名称
    product_name: Mapped[str] = mapped_column(String(150), nullable=False)
    # 商品编码
    product_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # 购买数量
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    # 商品单价
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # 行小计（数量 × 单价）
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
