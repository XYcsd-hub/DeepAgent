"""售后问题分析服务：整合订单、支付、物流、退款与投诉信息。

核心业务流程：
1. 读取订单并转换为输出模型，附带支付信息。
2. 调用退款服务判断订单退款资格与可退金额。
3. 查询最新物流记录、历史退款与关联投诉。
4. 汇总分析依据与处理建议，并给出推荐动作（refund / handoff / ticket / query）。

分析结果只在接口/工具响应中返回，不写库。

核心流程：
1. 订单读取（OrderService.get_order / OrderService.to_out）
获取订单与支付信息
根据订单 ID 读取订单实体并转换为输出模型，附带商品明细与最近一条支付记录。

2. 退款资格判断（RefundService.check_eligibility）
评估可退条件
按订单状态、签收时间与历史退款记录判断是否具备退款资格，并给出建议退款金额与原因。

3. 关联信息查询（Logistics / Refund / Complaint）
汇总物流退款投诉
查询该订单最新物流记录、历史退款与关联投诉，并识别物流状态为延误/异常/丢件或标记异常的情况。

4. 分析依据与建议生成（AfterSalesService.analyze）
输出处理结论
根据订单状态、退款资格与物流异常情况汇总 findings 与 suggestions，最终返回推荐动作（handoff / refund / ticket / query）。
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


# 售后问题分析服务，聚合多表信息生成处理建议
class AfterSalesService:
    """售后问题分析业务逻辑。"""

    # 初始化售后分析服务，注入数据库会话
    def __init__(self, db: Session) -> None:
        """初始化售后分析服务。"""
        self.db = db

    # 整合订单、支付、物流、退款与投诉信息，输出分析结论与建议
    def analyze(
        self,
        order_id: int,
        description: str = "",
        refund_reason: str | None = None,
    ) -> AfterSalesAnalysisOut:
        """整合订单状态、退款资格、物流与历史记录，给出处理建议。"""
        # 读取订单并转换为输出模型（附带商品明细与支付记录）
        order_service = OrderService(self.db)
        order = order_service.get_order(order_id)
        order_out = order_service.to_out(order)
        # 按订单状态、签收时间与历史退款判断退款资格
        eligibility = RefundService(self.db).check_eligibility(order_id)

        # 取该订单最新一条物流记录
        logistics = self.db.execute(
            select(Logistics)
            .where(Logistics.order_id == order.id)
            .order_by(Logistics.id.desc())
            .limit(1)
        ).scalar_one_or_none()

        # 查询历史退款记录（按 ID 倒序，最近一条在首位）
        refunds = list(
            self.db.execute(
                select(Refund)
                .where(Refund.order_id == order.id)
                .order_by(Refund.id.desc())
            )
            .scalars()
            .all()
        )
        # 查询关联投诉记录（按 ID 倒序，最近一条在首位）
        complaints = list(
            self.db.execute(
                select(Complaint)
                .where(Complaint.order_id == order.id)
                .order_by(Complaint.id.desc())
            )
            .scalars()
            .all()
        )

        # 物流异常判断：状态为延误/异常/丢件，或 tracking_info 中标记了异常
        logistics_abnormal = bool(
            logistics
            and (
                logistics.shipping_status in {"delayed", "exception", "lost"}
                or (logistics.tracking_info or {}).get("is_abnormal")
            )
        )

        # 汇总分析依据（findings），供接口/工具响应直接展示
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

        # 生成处理建议（suggestions）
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

        # 推荐动作优先级：不满足退款条件或已有投诉 -> 转人工；
        # 符合退款条件 -> 退款；物流异常 -> 建工单；否则仅查询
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
