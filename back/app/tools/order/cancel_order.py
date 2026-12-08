"""工具：取消订单（写操作，高风险，需权限 order:write）。

仅未发货订单可直接取消；已发货订单引导拒收或走退货退款流程。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Order, Payment
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)

_CANCELLABLE_STATUS = {"pending_payment", "paid"}


@tool(
    name="cancel_order",
    description=(
        "取消未发货订单并说明退款安排。属于写操作，需要 order:write 权限。"
        "已发货订单不能直接取消，需引导客户拒收或申请退货退款。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "order_no": {"type": "string", "description": "订单号（必填）"},
            "reason": {"type": "string", "description": "取消原因，例如 不想要了 / 地址填错"},
        },
        "required": ["order_no"],
        "additionalProperties": False,
    },
    permission="order:write",
    risk_level="high",
    tags=["order", "write", "cancel"],
)
def cancel_order(order_no: str, reason: str | None = None) -> dict[str, Any]:
    """取消订单，返回取消结果与退款提示。"""
    try:
        with session_scope() as session:
            order = (
                session.execute(select(Order).where(Order.order_no == order_no.strip()))
                .scalars()
                .first()
            )
            if order is None:
                raise LookupError("订单不存在")
            if order.order_status not in _CANCELLABLE_STATUS:
                return {
                    "cancelled": False,
                    "order_no": order.order_no,
                    "order_status": order.order_status,
                    "message": "订单已发货，无法直接取消。可拒收包裹，或签收后申请退货退款。",
                    "source": "database",
                }
            previous_status = order.order_status
            order.order_status = "cancelled"
            if reason:
                order.remark = f"{order.remark or ''} 取消原因：{reason}".strip()
            payment = (
                session.execute(
                    select(Payment)
                    .where(Payment.order_id == order.id)
                    .order_by(Payment.id.desc())
                    .limit(1)
                )
                .scalars()
                .first()
            )
            session.flush()
            return {
                "cancelled": True,
                "order_no": order.order_no,
                "previous_status": previous_status,
                "current_status": order.order_status,
                "reason": reason,
                "refund_plan": {
                    "amount": demo_data.money(order.payable_amount),
                    "channel": (
                        payment.payment_method if payment is not None else None
                    )
                    or "原支付渠道",
                    "eta": "1-3 个工作日原路退回",
                },
                "source": "database",
            }
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("cancel_order 数据库操作失败，回退演示数据: %s", exc)

    order = demo_data.find_order(order_no=order_no)
    if order is None:
        return {
            "cancelled": False,
            "order_no": order_no,
            "message": "未找到该订单。",
            "source": "demo",
        }
    if order["status"] not in _CANCELLABLE_STATUS:
        return {
            "cancelled": False,
            "order_no": order["order_no"],
            "order_status": order["status"],
            "message": "订单已发货，无法直接取消。可拒收包裹，或签收后申请退货退款。",
            "source": "demo",
        }
    previous_status = order["status"]
    for stored in demo_data.ORDERS:
        if stored["order_no"] == order["order_no"]:
            stored["status"] = "cancelled"
            if reason:
                stored["remark"] = f"{stored.get('remark') or ''} 取消原因：{reason}".strip()
            break
    return {
        "cancelled": True,
        "order_no": order["order_no"],
        "previous_status": previous_status,
        "current_status": "cancelled",
        "reason": reason,
        "refund_plan": {
            "amount": demo_data.money(order["payable_amount"]),
            "channel": order.get("payment_method") or "原支付渠道",
            "eta": "1-3 个工作日原路退回",
        },
        "source": "demo",
        "note": "当前为演示数据模式，修改仅在本次进程内生效。",
    }
