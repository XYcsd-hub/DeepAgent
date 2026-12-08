"""订单子 Agent：订单查询、收货信息修改与未发货订单取消。"""

from __future__ import annotations

import logging
from typing import Any

from app.agents.subagents import BaseSubAgent

logger = logging.getLogger(__name__)


class OrderAgent(BaseSubAgent):
    """订单业务子 Agent。"""

    name = "order"
    description = "查询订单详情与状态、修改收货信息、取消未发货订单"
    keywords = [
        "订单", "单号", "查单", "订单状态", "我的单", "买的东西", "下单",
        "改地址", "修改地址", "换地址", "收货地址", "改电话", "改收货",
        "取消订单", "取消", "不要了", "不想要", "还没发货", "发货了吗",
    ]
    tools = ["get_order", "modify_order", "cancel_order"]

    async def handle(self, query: str, context: dict[str, Any]) -> dict[str, Any]:
        """执行订单查询/修改/取消，返回契约结构。"""
        order_no = self.order_no(query, context)
        customer_id = self.customer_id(context)
        calls: list[tuple[str, dict[str, Any]]] = [
            (
                "get_order",
                {
                    "order_no": order_no,
                    "customer_id": None if order_no else customer_id,
                },
            )
        ]

        if order_no and self.wants(query, "取消", "不要了", "不想要", "退单"):
            calls.append(
                (
                    "cancel_order",
                    {"order_no": order_no, "reason": (query or "")[:120]},
                )
            )
        elif order_no and self.wants(
            query, "改地址", "修改地址", "换地址", "改电话", "改收货", "改备注"
        ):
            arguments: dict[str, Any] = {"order_no": order_no}
            address = self.extract_address(query)
            phone = self.extract_phone(query)
            if address:
                arguments["shipping_address"] = {"detail": address}
            if phone:
                arguments["receiver_phone"] = phone
            if "备注" in (query or ""):
                arguments["remark"] = (query or "")[:200]
            if len(arguments) > 1:
                calls.append(("modify_order", arguments))

        results = self.run_tools(calls, context)
        summary = self._summary(results)
        data = self.merged_data(results)
        data["next_action"] = self._next_action(results)
        return self.build_response(summary, results, data)

    # ------------------------------------------------------------------ 汇总
    def _summary(self, results: list[dict[str, Any]]) -> str:
        order = self.first_data(results, "get_order")
        if order.get("found") is False:
            return str(
                order.get("message")
                or "没有找到匹配的订单，请提供订单号或下单手机号，我再帮您查询。"
            )
        parts: list[str] = []
        if order:
            parts.append(
                f"订单 {order.get('order_no')} 当前状态为"
                f"{self.status_label(order.get('status'))}，"
                f"实付 {order.get('payable_amount', 0)} 元。"
            )
            items = order.get("items") or []
            if items:
                names = "、".join(
                    f"{item.get('name')}×{item.get('quantity', 1)}" for item in items
                )
                parts.append(f"商品：{names}。")
            logistics = order.get("logistics") or {}
            if logistics:
                parts.append(
                    f"物流：{logistics.get('carrier')} "
                    f"{logistics.get('tracking_no')}，"
                    f"当前{self.status_label(logistics.get('status'))}"
                    f"（{logistics.get('current_location') or '位置待更新'}）。"
                )
        modified = self.first_data(results, "modify_order")
        if modified:
            if modified.get("modified"):
                parts.append(
                    "订单收货信息已按您的要求修改："
                    + "、".join(modified.get("changed_fields") or [])
                    + "。"
                )
            elif modified.get("message"):
                parts.append(str(modified["message"]))
        cancelled = self.first_data(results, "cancel_order")
        if cancelled:
            if cancelled.get("cancelled"):
                refund_plan = cancelled.get("refund_plan") or {}
                parts.append(
                    f"订单已取消，{refund_plan.get('amount', 0)} 元将"
                    f"{refund_plan.get('eta', '1-3 个工作日原路退回')}。"
                )
            elif cancelled.get("message"):
                parts.append(str(cancelled["message"]))
        errors = self.errors_text(results)
        if errors:
            parts.append(f"部分信息未能获取（{errors}），建议转人工核实。")
        return "".join(parts) or "订单信息已查询完成。"

    def _next_action(self, results: list[dict[str, Any]]) -> str:
        cancelled = self.first_data(results, "cancel_order")
        if cancelled.get("cancelled"):
            return "取消已完成，可告知客户退款到账时效。"
        if self.first_data(results, "modify_order").get("modified"):
            return "修改已完成，提醒客户核对新地址与电话。"
        return "如客户需要改地址/取消，请确认订单状态后继续操作。"
