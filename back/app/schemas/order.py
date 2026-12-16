"""订单数据结构：orders / order_items / payments。

严格对应 24 表：
- 订单主表只使用 orders 的字段；
- 商品明细写入 order_items；
- 支付记录写入 payments；
- currency、receiver_name/receiver_phone、placed_at 等旧字段没有对应列，已移除。

本模块定义订单、商品明细与支付记录的创建/更新/输出模型，以及订单取消与时间线模型。

核心流程：
1. 明细与支付子模型（OrderItemCreate / PaymentCreate）
接收订单关联数据
OrderItemCreate 要求 product_name 非空、quantity 大于 0、unit_price 不小于 0，subtotal 可留空由服务计算；PaymentCreate 定义 payment_no、payment_method、amount、payment_status 与 transaction_no。

2. 订单创建与更新（OrderCreate / OrderUpdate）
接收订单主数据
OrderCreate 要求 customer_id 大于 0、金额字段不小于 0，内嵌 items 与可选 payment；两者均通过 _check_status 校验 order_status 属于 OrderStatus.ALL，OrderUpdate 字段全部可选且仅在提供时校验。

3. 订单输出模型（OrderOut / OrderItemOut / PaymentOut）
序列化订单聚合结构
均开启 from_attributes，OrderOut 输出订单主表字段并聚合 items（OrderItemOut）与 payments（PaymentOut）列表。

4. 取消订单模型（OrderCancelRequest / OrderCancelResponse）
承载取消接口
取消请求可携带最长 255 字符的取消原因 reason；响应返回 order_id、order_no、order_status、可选的关联退款单号 refund_no 与提示 message。

5. 时间线模型（TimelineNode / OrderTimelineResponse）
描述订单状态时间线
TimelineNode 记录 status、label、timestamp、description 与 completed；OrderTimelineResponse 返回 order_id、order_no、current_status 及节点列表 nodes。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import OrderStatus


# 订单商品明细请求
class OrderItemCreate(BaseModel):
    """订单商品明细（order_items）。"""

    product_name: str = Field(..., min_length=1, max_length=150)
    product_code: str | None = Field(None, max_length=50)
    # 购买数量，必须大于 0
    quantity: int = Field(..., gt=0)
    # 单价
    unit_price: float = Field(..., ge=0)
    # 小计金额，留空时由服务层计算
    subtotal: float | None = Field(None, ge=0, description="留空按 quantity * unit_price 计算")


# 订单商品明细输出
class OrderItemOut(BaseModel):
    """订单商品明细输出。"""

    # 支持从 ORM 对象读取属性
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    product_name: str
    product_code: str | None = None
    quantity: int
    unit_price: float
    subtotal: float
    created_at: datetime | None = None


# 支付记录请求
class PaymentCreate(BaseModel):
    """支付记录（payments），随订单创建时可选。"""

    payment_no: str | None = Field(None, max_length=50)
    payment_method: str | None = Field(None, max_length=30)
    amount: float = Field(0, ge=0)
    payment_status: str = Field("pending", max_length=30)
    paid_at: datetime | None = None
    # 第三方支付流水号
    transaction_no: str | None = Field(None, max_length=100)


# 支付记录输出
class PaymentOut(BaseModel):
    """支付记录输出。"""

    # 支持从 ORM 对象读取属性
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


# 创建订单请求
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

    # 校验订单状态是否属于允许的枚举值
    @field_validator("order_status")
    @classmethod
    def _check_status(cls, value: str) -> str:
        if value not in OrderStatus.ALL:
            raise ValueError(f"订单状态不合法，可选: {', '.join(OrderStatus.ALL)}")
        return value


# 更新订单请求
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

    # 校验订单状态（若提供）
    @field_validator("order_status")
    @classmethod
    def _check_status(cls, value: str | None) -> str | None:
        if value is not None and value not in OrderStatus.ALL:
            raise ValueError(f"订单状态不合法，可选: {', '.join(OrderStatus.ALL)}")
        return value


# 订单输出
class OrderOut(BaseModel):
    """订单输出模型（orders + order_items + payments）。"""

    # 支持从 ORM 对象读取属性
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


# 取消订单请求
class OrderCancelRequest(BaseModel):
    """取消订单请求。"""

    reason: str | None = Field(None, max_length=255, description="取消原因")


# 取消订单结果
class OrderCancelResponse(BaseModel):
    """取消订单结果；已支付订单会同时生成退款申请。"""

    order_id: int
    order_no: str
    order_status: str
    refund_no: str | None = None
    message: str = "订单已取消"


# 订单时间线节点
class TimelineNode(BaseModel):
    """订单时间线节点。"""

    # 节点状态及展示名称
    status: str
    label: str
    timestamp: datetime | None = None
    description: str | None = None
    # 该节点是否已完成
    completed: bool = False


# 订单时间线响应
class OrderTimelineResponse(BaseModel):
    """订单状态时间线。"""

    order_id: int
    order_no: str
    current_status: str
    nodes: list[TimelineNode] = Field(default_factory=list)
