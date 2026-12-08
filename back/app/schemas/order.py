"""订单数据结构：orders / order_items / payments。

严格对应 24 表：
- 订单主表只使用 orders 的字段；
- 商品明细写入 order_items；
- 支付记录写入 payments；
- currency、receiver_name/receiver_phone、placed_at 等旧字段没有对应列，已移除。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import OrderStatus


class OrderItemCreate(BaseModel):
    """订单商品明细（order_items）。"""

    product_name: str = Field(..., min_length=1, max_length=150)
    product_code: str | None = Field(None, max_length=50)
    quantity: int = Field(..., gt=0)
    unit_price: float = Field(..., ge=0)
    subtotal: float | None = Field(None, ge=0, description="留空按 quantity * unit_price 计算")


class OrderItemOut(BaseModel):
    """订单商品明细输出。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    product_name: str
    product_code: str | None = None
    quantity: int
    unit_price: float
    subtotal: float
    created_at: datetime | None = None


class PaymentCreate(BaseModel):
    """支付记录（payments），随订单创建时可选。"""

    payment_no: str | None = Field(None, max_length=50)
    payment_method: str | None = Field(None, max_length=30)
    amount: float = Field(0, ge=0)
    payment_status: str = Field("pending", max_length=30)
    paid_at: datetime | None = None
    transaction_no: str | None = Field(None, max_length=100)


class PaymentOut(BaseModel):
    """支付记录输出。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    payment_no: str
    payment_method: str | None = None
    amount: float
    payment_status: str
    paid_at: datetime | None = None
    transaction_no: str | None = None
    created_at: datetime | None = None


class OrderCreate(BaseModel):
    """创建订单请求。"""

    order_no: str | None = Field(None, max_length=50, description="订单号，留空自动生成")
    customer_id: int = Field(..., gt=0, description="客户 ID")
    total_amount: float = Field(0, ge=0, description="订单总额")
    discount_amount: float = Field(0, ge=0, description="优惠金额")
    payable_amount: float | None = Field(None, ge=0, description="应付金额，留空自动计算")
    paid_amount: float = Field(0, ge=0, description="已付金额")
    order_status: str = Field(OrderStatus.PENDING_PAYMENT, description="订单状态")
    payment_status: str = Field("unpaid", max_length=30, description="支付状态")
    shipping_address: str | None = Field(None, max_length=255)
    remark: str | None = None
    items: list[OrderItemCreate] = Field(default_factory=list)
    payment: PaymentCreate | None = Field(None, description="可选的支付记录")

    @field_validator("order_status")
    @classmethod
    def _check_status(cls, value: str) -> str:
        if value not in OrderStatus.ALL:
            raise ValueError(f"订单状态不合法，可选: {', '.join(OrderStatus.ALL)}")
        return value


class OrderUpdate(BaseModel):
    """更新订单请求（字段均可选）。"""

    total_amount: float | None = Field(None, ge=0)
    discount_amount: float | None = Field(None, ge=0)
    payable_amount: float | None = Field(None, ge=0)
    paid_amount: float | None = Field(None, ge=0)
    order_status: str | None = None
    payment_status: str | None = Field(None, max_length=30)
    shipping_address: str | None = Field(None, max_length=255)
    remark: str | None = None
    items: list[OrderItemCreate] | None = None

    @field_validator("order_status")
    @classmethod
    def _check_status(cls, value: str | None) -> str | None:
        if value is not None and value not in OrderStatus.ALL:
            raise ValueError(f"订单状态不合法，可选: {', '.join(OrderStatus.ALL)}")
        return value


class OrderOut(BaseModel):
    """订单输出模型（orders + order_items + payments）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_no: str
    customer_id: int
    total_amount: float = 0
    discount_amount: float = 0
    payable_amount: float = 0
    paid_amount: float = 0
    order_status: str
    payment_status: str = "unpaid"
    shipping_address: str | None = None
    remark: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    items: list[OrderItemOut] = Field(default_factory=list)
    payments: list[PaymentOut] = Field(default_factory=list)


class OrderCancelRequest(BaseModel):
    """取消订单请求。"""

    reason: str | None = Field(None, max_length=255, description="取消原因")


class OrderCancelResponse(BaseModel):
    """取消订单结果；已支付订单会同时生成退款申请。"""

    order_id: int
    order_no: str
    order_status: str
    refund_no: str | None = None
    message: str = "订单已取消"


class TimelineNode(BaseModel):
    """订单时间线节点。"""

    status: str
    label: str
    timestamp: datetime | None = None
    description: str | None = None
    completed: bool = False


class OrderTimelineResponse(BaseModel):
    """订单状态时间线。"""

    order_id: int
    order_no: str
    current_status: str
    nodes: list[TimelineNode] = Field(default_factory=list)
