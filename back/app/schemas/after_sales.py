"""售后问题分析数据结构（计算值，不落库）。

定义售后问题分析接口使用的请求与响应模型：
- AfterSalesAnalysisRequest：客户提交的售后描述与拟退款原因；
- AfterSalesAnalysisOut：聚合订单、支付、物流、退款、投诉及建议的分析结果。

核心流程：
1. 售后请求构造（AfterSalesAnalysisRequest）
接收客户描述
收集客户对售后问题的文字描述 description（最长 1000 字符）与拟退款原因 refund_reason（最长 500 字符），两项均可选。

2. 关联数据聚合（AfterSalesAnalysisOut）
汇总订单与售后信息
输出模型将订单 order、可选支付 payment、可选物流 logistics、退款列表 refunds 与投诉列表 complaints 聚合到同一结构中。

3. 资格与建议输出（RefundEligibilityOut / findings / suggestions）
给出判断与建议
包含退款资格判断结果 eligibility、问题发现列表 findings、处理建议列表 suggestions、推荐动作 recommended_action（默认 query）以及生成时间 generated_at。

4. 接口使用方式（不落库计算值）
供分析接口序列化返回
复用 order、logistics、refund、complaint 等子模块的输出模型，作为售后问题分析接口的响应结构，仅在请求时计算，不写入数据库。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.complaint import ComplaintOut
from app.schemas.logistics import LogisticsOut
from app.schemas.order import OrderOut, PaymentOut
from app.schemas.refund import RefundEligibilityOut, RefundOut


# 售后问题分析请求
class AfterSalesAnalysisRequest(BaseModel):
    """售后问题分析请求。"""

    # 客户对售后问题的文字描述
    description: str | None = Field(None, max_length=1000, description="客户描述")
    # 计划申请退款的原因
    refund_reason: str | None = Field(None, max_length=500, description="拟退款原因")


# 售后问题分析结果
class AfterSalesAnalysisOut(BaseModel):
    """售后问题分析结果：订单、支付、物流、退款、投诉与建议。"""

    order: OrderOut
    payment: PaymentOut | None = None
    logistics: LogisticsOut | None = None
    refunds: list[RefundOut] = Field(default_factory=list)
    complaints: list[ComplaintOut] = Field(default_factory=list)
    # 退款资格判断结果
    eligibility: RefundEligibilityOut
    # 问题发现列表
    findings: list[str] = Field(default_factory=list)
    # 处理建议列表
    suggestions: list[str] = Field(default_factory=list)
    # 推荐动作，默认仅查询
    recommended_action: str = "query"
    generated_at: datetime | None = None
