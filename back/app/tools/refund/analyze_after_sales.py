"""工具：售后问题分析（只读，需权限 refund:read）。"""

from __future__ import annotations

from app.core.exceptions import NotFoundError
from app.database.postgres.connection import session_scope
from app.harness.tool_manager.tool_schema import tool
from app.services.after_sales_service import AfterSalesService
from app.services.order_service import OrderService


@tool(
    name="analyze_after_sales",
    description=(
        "售后问题分析：整合订单状态、退款资格、物流与历史退款/投诉，"
        "给出处理建议与下一步动作"
    ),
    parameters={
        "type": "object",
        "properties": {
            "order_no": {"type": "string", "description": "订单号"},
            "description": {"type": "string", "description": "客户问题描述，可选"},
            "refund_reason": {"type": "string", "description": "拟退款原因，可选"},
        },
        "required": ["order_no"],
        "additionalProperties": False,
    },
    permission="refund:read",
    risk_level="low",
    tags=["refund", "read", "after_sales", "analysis"],
)
def analyze_after_sales(
    order_no: str,
    description: str | None = None,
    refund_reason: str | None = None,
) -> dict:
    """按订单号分析售后问题。"""
    with session_scope() as session:
        order = OrderService(session).get_order_by_no(order_no)
        if order is None:
            raise NotFoundError(f"订单不存在: {order_no}")
        result = AfterSalesService(session).analyze(
            order.id,
            description=description or "",
            refund_reason=refund_reason,
        )
        return result.model_dump(mode="json")


__all__ = ["analyze_after_sales"]
