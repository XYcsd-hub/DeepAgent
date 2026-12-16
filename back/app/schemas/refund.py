"""退款数据结构：refunds 表。

24 表字段：refund_no、order_id、payment_id、customer_id、refund_amount、
refund_reason、refund_status、processed_by、processed_at、created_at。
旧字段 amount/reason/description/eligibility/reviewer_id/review_remark/refunded_at
没有对应列，已移除或合并。

本模块定义退款的创建/更新/输出模型，以及退款资格查询与审批相关模型。

核心流程：
1. 退款创建与更新（RefundCreate / RefundUpdate）
接收退款申请数据
RefundCreate 要求 order_id 大于 0、reason 非空（1~500 字符），amount 可留空使用建议金额，description 会合并到 refund_reason；RefundUpdate 将 refund_amount、refund_reason、refund_status、processed_by、processed_at 设为可选，并用 _check_status 校验 refund_status 属于 RefundStatus.ALL。

2. 退款输出模型（RefundOut）
序列化 refunds 表
开启 from_attributes，输出 refund_no、order_id、payment_id、customer_id、refund_amount、refund_reason、refund_status、processed_by/processed_at 与创建时间。

3. 退款资格查询（RefundEligibilityRequest / RefundEligibilityOut）
承载资格判断
请求要求 order_id 大于 0 并可携带拟退款原因 reason；结果返回 eligible、reasons、suggested_amount、max_refundable_amount、days_since_delivery、命中政策 policy 等计算字段，不落库。

4. 退款审批模型（RefundReviewRequest / RefundReviewResponse）
承载审批接口
审批请求可追加审核意见 remark（并入 refund_reason）与核准金额 amount；响应返回 refund_id、refund_no、refund_status、order_id、order_status 与提示 message。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import RefundStatus


# 创建退款申请请求
class RefundCreate(BaseModel):
    """创建退款申请请求。"""

    # 申请退款的订单
    order_id: int = Field(..., gt=0, description="订单 ID")
    # 退款金额，留空时使用系统建议金额
    amount: float | None = Field(None, gt=0, description="退款金额，留空使用建议金额")
    reason: str = Field(..., min_length=1, max_length=500, description="退款原因")
    # 补充说明，会与退款原因合并
    description: str | None = Field(None, description="补充说明，会合并到 refund_reason")


# 更新退款申请请求
class RefundUpdate(BaseModel):
    """更新退款申请请求（管理端）。"""

    refund_amount: float | None = Field(None, gt=0)
    refund_reason: str | None = Field(None, max_length=1000)
    refund_status: str | None = None
    processed_by: int | None = Field(None, gt=0)
    processed_at: datetime | None = None

    # 校验退款状态是否属于允许的枚举值
    @field_validator("refund_status")
    @classmethod
    def _check_status(cls, value: str | None) -> str | None:
        if value is not None and value not in RefundStatus.ALL:
            raise ValueError(f"退款状态不合法，可选: {', '.join(RefundStatus.ALL)}")
        return value


# 退款输出
class RefundOut(BaseModel):
    """退款输出模型。"""

    # 支持从 ORM 对象读取属性
    model_config = ConfigDict(from_attributes=True)

    id: int
    refund_no: str
    order_id: int
    payment_id: int | None = None
    customer_id: int
    refund_amount: float = 0
    refund_reason: str | None = None
    refund_status: str = "pending"
    processed_by: int | None = None
    processed_at: datetime | None = None
    created_at: datetime | None = None


# 退款资格查询请求
class RefundEligibilityRequest(BaseModel):
    """退款资格查询请求。"""

    order_id: int = Field(..., gt=0)
    reason: str | None = Field(None, max_length=500, description="拟退款原因，可选")


# 退款资格判断结果
class RefundEligibilityOut(BaseModel):
    """退款资格判断结果（不落库）。"""

    order_id: int
    order_no: str
    order_status: str
    # 是否满足退款条件
    eligible: bool
    # 判断依据说明列表
    reasons: list[str] = Field(default_factory=list)
    suggested_amount: float = 0
    max_refundable_amount: float = 0
    delivered_at: datetime | None = None
    days_since_delivery: int | None = None
    # 命中的退款政策
    policy: dict = Field(default_factory=dict)
    order_status_before: str | None = None


# 退款审批请求
class RefundReviewRequest(BaseModel):
    """退款审批请求。"""

    remark: str | None = Field(None, max_length=500, description="审核意见，追加到 refund_reason")
    amount: float | None = Field(None, gt=0, description="核准金额，留空按申请金额")


# 退款审批结果
class RefundReviewResponse(BaseModel):
    """退款审批结果。"""

    refund_id: int
    refund_no: str
    refund_status: str
    order_id: int
    order_status: str | None = None
    message: str = "操作成功"
