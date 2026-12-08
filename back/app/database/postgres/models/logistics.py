"""物流表模型（对应 public.logistics）。"""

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


class Logistics(Base, TimestampMixin):
    __tablename__ = "logistics"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_logistics_order_id"),
        UniqueConstraint("logistics_no", name="uq_logistics_logistics_no"),
        Index("ix_logistics_shipping_status", "shipping_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
    )
    logistics_no: Mapped[str] = mapped_column(String(50), nullable=False)
    carrier: Mapped[str | None] = mapped_column(String(100), nullable=True)
    shipping_status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="pending"
    )
    shipping_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    tracking_info: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
