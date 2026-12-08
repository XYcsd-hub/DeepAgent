"""工具：查询退款状态（只读）。

支持退款单号、订单号或客户ID查询；返回退款进度、金额、审核信息与到账时效。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Order, Refund
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)

_STATUS_TEXT = {
    "pending": "待审核",
    "approved": "审核通过",
    "processing": "退款处理中",
    "succeeded": "退款成功",
    "rejected": "退款被驳回",
    "failed": "退款失败",
}


@tool(
    name="query_refund",
    description=(
        "查询退款申请状态与进度：待审核/审核通过/处理中/成功/驳回，含金额与到账时效。"
        "支持退款单号、订单号或客户ID。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "refund_no": {"type": "string", "description": "退款单号，例如 RF202612010001"},
            "order_no": {"type": "string", "description": "订单号"},
            "customer_id": {"type": "integer", "description": "客户ID，查询最近一笔退款"},
        },
        "additionalProperties": False,
    },
    permission="refund:read",
    risk_level="low",
    tags=["refund", "read"],
)
def query_refund(
    refund_no: str | None = None,
    order_no: str | None = None,
    customer_id: int | None = None,
) -> dict[str, Any]:
    """查询退款状态。"""
    if not refund_no and not order_no and customer_id is None:
        return {
            "found": False,
            "message": "请提供退款单号、订单号或客户ID，我帮您查询退款进度。",
            "source": "demo",
        }
    try:
        with session_scope() as session:
            stmt = select(Refund)
            if customer_id is not None:
                stmt = stmt.where(Refund.customer_id == int(customer_id))
            if refund_no:
                stmt = stmt.where(Refund.refund_no == refund_no.strip())
            elif order_no:
                order = (
                    session.execute(
                        select(Order).where(Order.order_no == order_no.strip())
                    )
                    .scalars()
                    .first()
                )
                if order is None:
                    raise LookupError("订单不存在")
                if (
                    customer_id is not None
                    and int(order.customer_id) != int(customer_id)
                ):
                    raise LookupError("无权访问该订单的退款")
                stmt = stmt.where(Refund.order_id == order.id)
            refund = session.execute(stmt.order_by(Refund.id.desc())).scalars().first()
            if refund is None:
                raise LookupError("退款记录不存在")
            if (
                customer_id is not None
                and int(refund.customer_id) != int(customer_id)
            ):
                raise LookupError("无权访问该退款记录")
            order = session.get(Order, refund.order_id)
            data = demo_data.refund_to_dict(refund)
            data.update(
                {
                    "found": True,
                    "order_no": order.order_no if order is not None else None,
                    "status_text": _STATUS_TEXT.get(
                        refund.refund_status, refund.refund_status
                    ),
                    "eta": "审核通过后 1-3 个工作日原路退回",
                    "source": "database",
                }
            )
            return data
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("query_refund 查询数据库失败，回退演示数据: %s", exc)

    record = demo_data.find_refund(
        refund_no=refund_no, order_no=order_no, customer_id=customer_id
    )
    if record is None:
        return {
            "found": False,
            "message": "没有查询到退款记录，请确认退款单号或订单号。",
            "source": "demo",
        }
    data = demo_data.refund_to_dict(demo_data.as_object(record))
    data.update(
        {
            "found": True,
            "order_no": record.get("order_no"),
            "status_text": _STATUS_TEXT.get(record["status"], record["status"]),
            "eta": "审核通过后 1-3 个工作日原路退回",
            "source": "demo",
        }
    )
    return data
