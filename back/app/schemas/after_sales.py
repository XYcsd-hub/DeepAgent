"""售后问题分析数据结构（计算值，不落库）。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.complaint import ComplaintOut
from app.schemas.logistics import LogisticsOut
from app.schemas.order import OrderOut, PaymentOut
from app.schemas.refund import RefundEligibilityOut, RefundOut


class AfterSalesAnalysisRequest(BaseModel):
    """售后问题分析请求。"""

    description: str | None = Field(None, max_length=1000, description="客户描述")
    refund_reason: str | None = Field(None, max_length=500, description="拟退款原因")


class AfterSalesAnalysisOut(BaseModel):
    """售后问题分析结果：订单、支付、物流、退款、投诉与建议。"""

    order: OrderOut
    payment: PaymentOut | None = None
    logistics: LogisticsOut | None = None
    refunds: list[RefundOut] = Field(default_factory=list)
    complaints: list[ComplaintOut] = Field(default_factory=list)
    eligibility: RefundEligibilityOut
    findings: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    recommended_action: str = "query"
    generated_at: datetime | None = None
