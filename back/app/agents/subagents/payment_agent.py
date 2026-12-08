"""支付与退款子 Agent：退款资格判断、退款申请创建与进度查询。"""

from __future__ import annotations

import logging
from typing import Any

from app.agents.subagents import BaseSubAgent

logger = logging.getLogger(__name__)


class PaymentAgent(BaseSubAgent):
    """支付与退款业务子 Agent。"""

    name = "payment"
    description = "判断退款资格、创建退款申请、查询退款进度与到账时效"
    keywords = [
        "退款", "退钱", "退我", "退一下", "申请退", "仅退款", "退货", "售后",
        "退款进度", "退款单", "到账", "打款", "多久退", "能不能退", "可以退吗",
        "支付", "付款", "扣款", "重复支付", "发票退款",
    ]
    tools = [
        "check_refund_eligibility",
        "analyze_after_sales",
        "create_refund",
        "query_refund",
        "get_order",
    ]

    async def handle(self, query: str, context: dict[str, Any]) -> dict[str, Any]:
        """执行退款相关工具，返回契约结构。"""
        order_no = self.order_no(query, context)
        customer_id = self.customer_id(context)
        refund_no = self.refund_no(query, context)
        reason = self._reason(query)
        calls: list[tuple[str, dict[str, Any]]] = []

        if refund_no:
            calls.append(("query_refund", {"refund_no": refund_no}))
        else:
            if order_no:
                calls.append(
                    (
                        "analyze_after_sales",
                        {
                            "order_no": order_no,
                            "description": (query or "")[:200],
                            "refund_reason": reason,
                        },
                    )
                )
            calls.append(
                (
                    "check_refund_eligibility",
                    {
                        "order_no": order_no,
                        "customer_id": None if order_no else customer_id,
                        "reason": reason,
                    },
                )
            )
            if order_no and self.wants(
                query, "申请退款", "帮我退", "我要退", "要退款", "退一下", "提交退款", "办理退款"
            ):
                calls.append(
                    (
                        "create_refund",
                        {
                            "order_no": order_no,
                            "reason": reason,
                            "description": (query or "")[:200],
                        },
                    )
                )
            elif order_no or customer_id is not None:
                calls.append(
                    (
                        "query_refund",
                        {
                            "refund_no": None,
                            "order_no": order_no,
                            "customer_id": None if order_no else customer_id,
                        },
                    )
                )

        results = self.run_tools(calls, context, limit=max(len(calls), 3))
        summary = self._summary(results)
        data = self.merged_data(results)
        data["next_action"] = self._next_action(results)
        return self.build_response(summary, results, data)

    # ------------------------------------------------------------------ 辅助
    @staticmethod
    def _reason(query: str) -> str:
        """从客户描述中推断退款原因。"""
        text = query or ""
        if any(word in text for word in ("质量", "破损", "损坏", "坏", "故障", "瑕疵")):
            return "质量问题"
        if any(word in text for word in ("发错", "错发", "少件", "漏发")):
            return "发错/少件"
        if any(word in text for word in ("不想要", "不喜欢", "买错", "多买")):
            return "不想要了"
        if any(word in text for word in ("物流", "没收到", "丢件")):
            return "物流原因未收到"
        return "客户申请退款"

    def _summary(self, results: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        eligibility = self.first_data(results, "check_refund_eligibility")
        if eligibility:
            if eligibility.get("eligible"):
                parts.append(
                    f"该订单符合退款条件（可退 {eligibility.get('suggested_amount', 0)} 元）："
                    + "；".join(str(item) for item in eligibility.get("reasons") or [])
                    + "。"
                )
            else:
                parts.append(
                    "该订单暂不符合退款条件："
                    + "；".join(str(item) for item in eligibility.get("reasons") or [])
                    + "。"
                )
        created = self.first_data(results, "create_refund")
        if created:
            if created.get("created"):
                parts.append(
                    f"退款申请已提交，退款单号 {created.get('refund_no')}，"
                    f"金额 {created.get('amount', 0)} 元，当前状态为"
                    f"{self.status_label(created.get('status'))}，"
                    "审核通过后 1-3 个工作日原路退回。"
                )
            elif created.get("message"):
                parts.append(str(created["message"]))
        refund = self.first_data(results, "query_refund")
        if refund:
            if refund.get("found") is False:
                parts.append(str(refund.get("message") or "暂未查询到退款记录。"))
            else:
                parts.append(
                    f"退款单 {refund.get('refund_no')} 当前状态为"
                    f"{refund.get('status_text') or self.status_label(refund.get('status'))}，"
                    f"退款金额 {refund.get('amount', 0)} 元，"
                    f"{refund.get('eta', '审核通过后 1-3 个工作日到账')}。"
                )
        errors = self.errors_text(results)
        if errors:
            parts.append(f"部分信息查询失败（{errors}），建议转人工核实。")
        return "".join(parts) or "退款信息已查询完成。"

    def _next_action(self, results: list[dict[str, Any]]) -> str:
        created = self.first_data(results, "create_refund")
        if created.get("created"):
            return "退款申请已创建，告知客户等待审核并关注到账。"
        eligibility = self.first_data(results, "check_refund_eligibility")
        if eligibility.get("eligible"):
            return "资格符合，可询问客户是否立即提交退款申请。"
        if eligibility:
            return "不符合退款条件，说明原因并提供质量问题售后等替代方案。"
        return "如客户需要办理退款，请提供订单号以便判断资格。"
