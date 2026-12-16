"""客户数据结构：客户资料、会员信息与历史记录聚合。

严格对应 24 表中的 ``customers`` 与 ``customer_memberships``：
- 客户主档只包含 customers 的字段；
- 会员等级、积分、成长值、有效期放在 customer_memberships；
- ``total_spent``、``tags``、``last_contact_at`` 等旧字段没有对应列，已移除。

本模块定义客户及会员信息的创建、更新、输出模型，以及客户历史记录聚合模型。

核心流程：
1. 客户创建与更新（CustomerCreate / CustomerUpdate）
接收客户主档与会员字段
CustomerCreate 要求 customer_name 非空，gender 限定 0~2、status 与 membership_status 限定 0~1、points/growth_value 不小于 0，并接收可选 membership_level 等会员字段；CustomerUpdate 将上述字段全部改为可选。

2. 会员信息输出（CustomerMembershipOut）
序列化 customer_memberships
开启 from_attributes，输出 membership_level、points、growth_value、start_at、expire_at 与 status 等会员字段。

3. 客户输出模型（CustomerOut）
序列化 customers 与会员信息
开启 from_attributes，输出客户主档字段 id、customer_no、account_user_id、customer_name、联系方式、来源、等级与状态等，并以可选字段 membership 承载会员信息。

4. 历史记录聚合（CustomerHistoryOut）
汇总客户关联数据
以 customer 为主体，聚合 orders、tickets、refunds、complaints、conversations 与 messages 列表，无数据时各列表默认为空数组。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.complaint import ComplaintOut
from app.schemas.order import OrderOut
from app.schemas.refund import RefundOut
from app.schemas.ticket import TicketOut


# 客户会员信息输出
class CustomerMembershipOut(BaseModel):
    """客户会员信息（customer_memberships）。"""

    # 支持从 ORM 对象读取属性
    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    customer_id: int | None = None
    # 会员等级
    membership_level: str
    # 积分与成长值
    points: int = 0
    growth_value: int = 0
    # 会员有效期
    start_at: datetime | None = None
    expire_at: datetime | None = None
    status: int = 1


# 创建客户请求
class CustomerCreate(BaseModel):
    """创建客户请求。"""

    customer_no: str | None = Field(
        None, max_length=50, description="客户编号，留空自动生成"
    )
    account_user_id: int | None = Field(
        None, gt=0, description="关联登录用户（customers.account_user_id）"
    )
    customer_name: str = Field(..., min_length=1, max_length=100)
    # 性别枚举：0 未知 / 1 男 / 2 女
    gender: int | None = Field(None, ge=0, le=2, description="0 未知 / 1 男 / 2 女")
    phone: str | None = Field(None, max_length=20)
    email: str | None = Field(None, max_length=100)
    company: str | None = Field(None, max_length=150)
    address: str | None = Field(None, max_length=255)
    customer_source: str | None = Field(None, max_length=50)
    customer_level: str | None = Field(None, max_length=20)
    status: int = Field(1, ge=0, le=1)
    remark: str | None = None

    # 可选的会员信息，写入 customer_memberships
    membership_level: str | None = Field(None, max_length=30)
    points: int = Field(0, ge=0)
    growth_value: int = Field(0, ge=0)
    membership_start_at: datetime | None = None
    membership_expire_at: datetime | None = None
    membership_status: int = Field(1, ge=0, le=1)


# 更新客户请求
class CustomerUpdate(BaseModel):
    """更新客户请求（字段均可选）。"""

    account_user_id: int | None = Field(None, gt=0)
    customer_name: str | None = Field(None, min_length=1, max_length=100)
    gender: int | None = Field(None, ge=0, le=2)
    phone: str | None = Field(None, max_length=20)
    email: str | None = Field(None, max_length=100)
    company: str | None = Field(None, max_length=150)
    address: str | None = Field(None, max_length=255)
    customer_source: str | None = Field(None, max_length=50)
    customer_level: str | None = Field(None, max_length=20)
    status: int | None = Field(None, ge=0, le=1)
    remark: str | None = None

    # 会员信息
    membership_level: str | None = Field(None, max_length=30)
    points: int | None = Field(None, ge=0)
    growth_value: int | None = Field(None, ge=0)
    membership_start_at: datetime | None = None
    membership_expire_at: datetime | None = None
    membership_status: int | None = Field(None, ge=0, le=1)


# 客户输出
class CustomerOut(BaseModel):
    """客户输出模型（customers + 可选 customer_memberships）。"""

    # 支持从 ORM 对象读取属性
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_no: str
    account_user_id: int | None = None
    customer_name: str
    gender: int | None = None
    phone: str | None = None
    email: str | None = None
    company: str | None = None
    address: str | None = None
    customer_source: str | None = None
    customer_level: str | None = None
    status: int = 1
    remark: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    # 可选的会员信息
    membership: CustomerMembershipOut | None = None


# 客户历史记录聚合
class CustomerHistoryOut(BaseModel):
    """客户历史记录聚合（无数据时均为空数组）。"""

    customer: CustomerOut
    # 订单、工单、退款、投诉、会话与消息记录
    orders: list[OrderOut] = Field(default_factory=list)
    tickets: list[TicketOut] = Field(default_factory=list)
    refunds: list[RefundOut] = Field(default_factory=list)
    complaints: list[ComplaintOut] = Field(default_factory=list)
    conversations: list[dict] = Field(default_factory=list)
    messages: list[dict] = Field(default_factory=list)
