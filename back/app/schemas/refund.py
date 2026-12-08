"""退款数据结构：refunds 表。

24 表字段：refund_no、order_id、payment_id、customer_id、refund_amount、
refund_reason、refund_status、processed_by、processed_at、created_at。
旧字段 amount/reason/description/eligibility/reviewer_id/review_remark/refunded_at
没有对应列，已移除或合并。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import RefundStatus


class RefundCreate(BaseModel):
    """创建退款申请请求。"""

    order_id: int = Field(..., gt=0, description="订单 ID")
    amount: float | None = Field(None, gt=0, description="退款金额，留空使用建议金额")
    reason: str = Field(..., min_length=1, max_length=500, description="退款原因")
    description: str | None = Field(None, description="补充说明，会合并到 refund_reason")


class RefundUpdate(BaseModel):
    """更新退款申请请求（管理端）。"""

    refund_amount: float | None = Field(None, gt=0)
    refund_reason: str | None = Field(None, max_length=1000)
    refund_status: str | None = None
    processed_by: int | None = Field(None, gt=0)
    processed_at: datetime | None = None

    @field_validator("refund_status")
    @classmethod
    def _check_status(cls, value: str | None) -> str | None:
        if value is not None and value not in RefundStatus.ALL:
            raise ValueError(f"退款状态不合法，可选: {', '.join(RefundStatus.ALL)}")
        return value


class RefundOut(BaseModel):
    """退款输出模型。"""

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


class RefundEligibilityRequest(BaseModel):
    """退款资格查询请求。"""

    order_id: int = Field(..., gt=0)
    reason: str | None = Field(None, max_length=500, description="拟退款原因，可选")


class RefundEligibilityOut(BaseModel):
    """退款资格判断结果（不落库）。"""

    order_id: int
    order_no: str
    order_status: str
    eligible: bool
    reasons: list[str] = Field(default_factory=list)
    suggested_amount: float = 0
    max_refundable_amount: float = 0
    delivered_at: datetime | None = None
    days_since_delivery: int | None = None
    policy: dict = Field(default_factory=dict)
    order_status_before: str | None = None


class RefundReviewRequest(BaseModel):
    """退款审批请求。"""

    remark: str | None = Field(None, max_length=500, description="审核意见，追加到 refund_reason")
    amount: float | None = Field(None, gt=0, description="核准金额，留空按申请金额")


class RefundReviewResponse(BaseModel):
    """退款审批结果。"""

    refund_id: int
    refund_no: str
    refund_status: str
    order_id: int
    order_status: str | None = None
    message: str = "操作成功"
