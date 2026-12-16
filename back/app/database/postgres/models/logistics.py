"""物流表模型（对应 public.logistics）。

记录订单的发货物流信息：每个订单最多一条物流记录（order_id 唯一），
物流单号 logistics_no 唯一；保存承运商 carrier、物流状态 shipping_status
（默认 pending）、收货地址、发货/签收时间，以及 JSONB 格式的物流轨迹
tracking_info。时间戳字段由 TimestampMixin 提供。

核心流程：
1. 表映射（Logistics）
映射 public.logistics
通过 __tablename__ 声明物流表并继承 TimestampMixin，获得 ORM 映射与时间戳字段。

2. 字段定义（Logistics.*）
描述订单物流信息
定义必填订单外键（RESTRICT）、唯一物流单号、承运商、物流状态、收货地址、发货/签收时间及 JSONB 物流轨迹 tracking_info。

3. 约束与索引（__table_args__）
保证一单一物流
通过 order_id 唯一约束限制每个订单最多一条物流记录，logistics_no 唯一约束防止单号重复，并为 shipping_status 建立检索索引。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base, TimestampMixin


# 物流表模型
class Logistics(Base, TimestampMixin):
    __tablename__ = "logistics"
    __table_args__ = (
        # 每个订单仅一条物流记录
        UniqueConstraint("order_id", name="uq_logistics_order_id"),
        # 物流单号唯一
        UniqueConstraint("logistics_no", name="uq_logistics_logistics_no"),
        # 按物流状态检索的索引
        Index("ix_logistics_shipping_status", "shipping_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 关联订单，存在物流记录时禁止删除订单
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
    )
    # 物流单号
    logistics_no: Mapped[str] = mapped_column(String(50), nullable=False)
    # 承运商
    carrier: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # 物流状态，默认 pending
    shipping_status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="pending"
    )
    # 收货地址
    shipping_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 发货时间
    shipped_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 签收时间
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 物流轨迹信息（JSONB）
    tracking_info: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
