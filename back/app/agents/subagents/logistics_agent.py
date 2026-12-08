"""物流子 Agent：物流轨迹查询、异常识别与异常上报。"""

from __future__ import annotations

import logging
from typing import Any

from app.agents.subagents import BaseSubAgent

logger = logging.getLogger(__name__)


class LogisticsAgent(BaseSubAgent):
    """物流业务子 Agent。"""

    name = "logistics"
    description = "查询物流轨迹与异常、上报物流异常、给出催件与赔付建议"
    keywords = [
        "物流", "快递", "运单", "到哪", "到哪了", "派送", "签收", "包裹", "配送",
        "顺丰", "圆通", "中通", "韵达", "京东物流", "ems", "发货了吗", "没收到",
        "滞留", "丢件", "破损", "延误", "不更新", "没更新", "催件", "催一下",
    ]
    tools = [
        "get_tracking_info",
        "analyze_logistics",
        "report_logistics_issue",
        "get_order",
    ]

    async def handle(self, query: str, context: dict[str, Any]) -> dict[str, Any]:
        """查询物流并在需要时上报异常，返回契约结构。"""
        tracking_no = self.tracking_no(query, context)
        order_no = self.order_no(query, context)
        customer_id = self.customer_id(context)
        calls: list[tuple[str, dict[str, Any]]] = [
            (
                "get_tracking_info",
                {
                    "tracking_no": tracking_no,
                    "order_no": order_no,
                    "customer_id": None if (tracking_no or order_no) else customer_id,
                },
            )
        ]
        results = self.run_tools(calls, context)
        tracking = self.first_data(results, "get_tracking_info")

        wants_report = self.wants(
            query, "异常", "滞留", "丢件", "破损", "催", "投诉", "一直不动", "不更新", "太慢"
        )
        analysis = tracking.get("abnormal_analysis") or {}
        if wants_report or analysis.get("is_abnormal"):
            issue_type = self._issue_type(query)
            report_args: dict[str, Any] = {
                "tracking_no": tracking.get("tracking_no") or tracking_no,
                "order_no": None if tracking.get("tracking_no") else order_no,
                "issue_type": issue_type,
                "description": (query or "")[:200],
            }
            if report_args.get("tracking_no") or report_args.get("order_no"):
                results += self.run_tools(
                    [("report_logistics_issue", report_args)], context, limit=1
                )

        summary = self._summary(results)
        data = self.merged_data(results)
        data["next_action"] = self._next_action(results)
        return self.build_response(summary, results, data)

    # ------------------------------------------------------------------ 辅助
    @staticmethod
    def _issue_type(query: str) -> str:
        text = query or ""
        if any(word in text for word in ("丢件", "丢失", "找不到")):
            return "lost"
        if any(word in text for word in ("破损", "损坏", "压坏")):
            return "damaged"
        if any(word in text for word in ("地址", "改派", "送错")):
            return "wrong_address"
        if any(word in text for word in ("拒收", "退回")):
            return "rejected"
        return "delay"

    def _summary(self, results: list[dict[str, Any]]) -> str:
        tracking = self.first_data(results, "get_tracking_info")
        parts: list[str] = []
        if tracking.get("found") is False:
            parts.append(str(tracking.get("message") or "暂未查询到物流信息。"))
        elif tracking:
            parts.append(
                f"包裹 {tracking.get('tracking_no')}（{tracking.get('carrier')}）"
                f"当前状态为{self.status_label(tracking.get('status'))}，"
                f"最新位置：{tracking.get('current_location') or '待更新'}。"
            )
            events = tracking.get("events") or []
            if events:
                latest = events[-1]
                parts.append(
                    f"最新轨迹：{latest.get('time')} {latest.get('location', '')} "
                    f"{latest.get('description', '')}。"
                )
            analysis = tracking.get("abnormal_analysis") or {}
            if analysis.get("is_abnormal"):
                stale = analysis.get("stale_hours")
                parts.append(
                    "系统判断该包裹存在物流异常"
                    + (f"（已 {stale} 小时无更新）" if stale else "")
                    + "，建议尽快联系承运商核实。"
                )
            estimated = tracking.get("estimated_delivery_at")
            if estimated:
                parts.append(f"预计送达时间：{estimated}。")
        reported = self.first_data(results, "report_logistics_issue")
        if reported:
            if reported.get("reported"):
                parts.append(
                    f"已登记物流异常（异常单号 {reported.get('issue_no')}，"
                    f"类型：{reported.get('issue_label')}），"
                    "我们会联系承运商处理并同步进展。"
                )
            elif reported.get("message"):
                parts.append(str(reported["message"]))
        errors = self.errors_text(results)
        if errors:
            parts.append(f"部分物流信息获取失败（{errors}）。")
        return "".join(parts) or "物流信息已查询完成。"

    def _next_action(self, results: list[dict[str, Any]]) -> str:
        if self.first_data(results, "report_logistics_issue").get("reported"):
            return "异常已上报，建议同步创建工单并承诺 4 小时内反馈。"
        tracking = self.first_data(results, "get_tracking_info")
        analysis = tracking.get("abnormal_analysis") or {}
        if analysis.get("is_abnormal"):
            return "可询问客户是否授权上报异常并创建工单跟进。"
        return "告知客户物流正常，并给出预计送达时间。"
