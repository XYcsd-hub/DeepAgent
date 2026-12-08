"""售后问题分析服务：整合订单、支付、物流、退款与投诉信息。

分析结果只在接口/工具响应中返回，不写库。
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.postgres.models import Complaint, Logistics, Refund
from app.schemas.after_sales import AfterSalesAnalysisOut
from app.schemas.complaint import ComplaintOut
from app.schemas.logistics import LogisticsOut
from app.schemas.refund import RefundOut
from app.services.order_service import OrderService
from app.services.refund_service import RefundService


class AfterSalesService:
    """售后问题分析业务逻辑。"""

    def __init__(self, db: Session) -> None:
        """初始化售后分析服务。"""
        self.db = db

    def analyze(
        self,
        order_id: int,
        description: str = "",
        refund_reason: str | None = None,
    ) -> AfterSalesAnalysisOut:
        """整合订单状态、退款资格、物流与历史记录，给出处理建议。"""
        order_service = OrderService(self.db)
        order = order_service.get_order(order_id)
        order_out = order_service.to_out(order)
        eligibility = RefundService(self.db).check_eligibility(order_id)

        logistics = self.db.execute(
            select(Logistics)
            .where(Logistics.order_id == order.id)
            .order_by(Logistics.id.desc())
            .limit(1)
        ).scalar_one_or_none()

        refunds = list(
            self.db.execute(
                select(Refund)
                .where(Refund.order_id == order.id)
                .order_by(Refund.id.desc())
            )
            .scalars()
            .all()
        )
        complaints = list(
            self.db.execute(
                select(Complaint)
                .where(Complaint.order_id == order.id)
                .order_by(Complaint.id.desc())
            )
            .scalars()
            .all()
        )

        logistics_abnormal = bool(
            logistics
            and (
                logistics.shipping_status in {"delayed", "exception", "lost"}
                or (logistics.tracking_info or {}).get("is_abnormal")
            )
        )

        findings: list[str] = [
            f"订单状态：{order.order_status}，支付状态：{order.payment_status}",
        ]
        findings.extend(f"退款资格：{reason}" for reason in eligibility.reasons)
        if logistics is not None:
            findings.append(
                f"物流状态：{logistics.shipping_status}"
                f"（运单 {logistics.logistics_no}）"
            )
            if logistics_abnormal:
                findings.append("物流存在异常，需先核实包裹状态")
        else:
            findings.append("暂无物流记录")
        if refunds:
            findings.append(
                f"历史退款 {len(refunds)} 条，最近状态 {refunds[0].refund_status}"
            )
        if complaints:
            findings.append(f"关联投诉 {len(complaints)} 条，最近状态 {complaints[0].status}")

        suggestions: list[str] = []
        if description:
            suggestions.append(f"客户诉求：{description[:100]}")
        if not eligibility.eligible:
            suggestions.append("当前不满足自动退款条件，建议转人工复核")
        else:
            suggestions.append(
                f"符合退款条件，可退款金额 {eligibility.suggested_amount} 元"
            )
        if logistics_abnormal:
            suggestions.append("先核实承运商异常并同步客户预计送达时间")
        if complaints:
            suggestions.append("已有投诉记录，优先同步投诉处理进度")
        suggestions.append("处理后通过工单日志记录结论并回访客户")

        if not eligibility.eligible or complaints:
            recommended_action = "handoff"
        elif eligibility.eligible:
            recommended_action = "refund"
        elif logistics_abnormal:
            recommended_action = "ticket"
        else:
            recommended_action = "query"

        return AfterSalesAnalysisOut(
            order=order_out,
            payment=order_out.payments[-1] if order_out.payments else None,
            logistics=LogisticsOut.model_validate(logistics) if logistics else None,
            refunds=[RefundOut.model_validate(item) for item in refunds],
            complaints=[ComplaintOut.model_validate(item) for item in complaints],
            eligibility=eligibility,
            findings=findings,
            suggestions=suggestions,
            recommended_action=recommended_action,
            generated_at=datetime.now(timezone.utc),
        )


__all__ = ["AfterSalesService"]
