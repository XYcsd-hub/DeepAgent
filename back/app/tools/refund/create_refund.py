"""工具：创建退款申请（写操作，高风险，需权限 refund:create）。

数据库路径使用 refunds 规范字段；数据库不可用时写入演示数据。
"""

from __future__ import annotations

import logging
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Logistics, Order, Payment, Refund
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data
from app.tools.refund.check_refund_eligibility import _evaluate_order

logger = logging.getLogger(__name__)

_ACTIVE_STATUSES = ("pending", "approved", "processing")


@tool(
    name="create_refund",
    description=(
        "为客户创建退款申请（需先确认订单与退款资格）。属于写操作，需要 refund:create 权限。"
        "会自动校验资格、防重复申请，并返回退款单号与预计到账时间。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "order_no": {"type": "string", "description": "订单号（必填）"},
            "reason": {"type": "string", "description": "退款原因（必填），例如 质量问题 / 不想要了"},
            "amount": {"type": "number", "description": "退款金额，缺省为订单实付金额"},
            "description": {"type": "string", "description": "补充说明，例如商品问题描述"},
        },
        "required": ["order_no", "reason"],
        "additionalProperties": False,
    },
    permission="refund:create",
    risk_level="high",
    tags=["refund", "write"],
)
def create_refund(
    order_no: str,
    reason: str,
    amount: float | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """创建退款申请，返回退款单信息。"""
    refund_no = f"RF{demo_data.now().strftime('%Y%m%d')}{uuid.uuid4().hex[:4].upper()}"
    try:
        with session_scope() as session:
            order = (
                session.execute(select(Order).where(Order.order_no == order_no.strip()))
                .scalars()
                .first()
            )
            if order is None:
                raise LookupError("订单不存在")
            existing = (
                session.execute(
                    select(Refund).where(
                        Refund.order_id == order.id,
                        Refund.refund_status.in_(_ACTIVE_STATUSES),
                    )
                )
                .scalars()
                .first()
            )
            if existing is not None:
                return {
                    "created": False,
                    "order_no": order.order_no,
                    "refund_no": existing.refund_no,
                    "message": "该订单已有处理中的退款申请，请勿重复提交。",
                    "existing_refund": demo_data.refund_to_dict(existing),
                    "source": "database",
                }
            logistics = (
                session.execute(
                    select(Logistics).where(Logistics.order_id == order.id)
                )
                .scalars()
                .first()
            )
            eligibility = _evaluate_order(
                order_no=order.order_no,
                status=order.order_status,
                payable_amount=demo_data.money(order.payable_amount),
                delivered_at=getattr(logistics, "delivered_at", None),
                reason=reason,
                amount=amount,
            )
            if not eligibility["eligible"]:
                return {
                    "created": False,
                    "order_no": order.order_no,
                    "message": "订单不符合退款条件，未创建退款申请。",
                    "eligibility": eligibility,
                    "source": "database",
                }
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
            refund_reason = reason.strip()
            if description:
                refund_reason = f"{refund_reason} | {description.strip()}"
            refund = Refund(
                refund_no=refund_no,
                order_id=order.id,
                payment_id=payment.id if payment is not None else None,
                customer_id=order.customer_id,
                refund_amount=Decimal(str(eligibility["suggested_amount"])),
                refund_reason=refund_reason,
                refund_status="pending",
            )
            session.add(refund)
            order.order_status = "refunding"
            session.flush()
            data = demo_data.refund_to_dict(refund)
            data.update(
                {
                    "created": True,
                    "order_no": order.order_no,
                    "eligibility": eligibility,
                    "eta": "审核通过后 1-3 个工作日原路退回",
                    "source": "database",
                }
            )
            return data
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("create_refund 数据库操作失败，回退演示数据: %s", exc)

    order = demo_data.find_order(order_no=order_no)
    if order is None:
        return {
            "created": False,
            "order_no": order_no,
            "message": "未找到该订单，无法创建退款申请。",
            "source": "demo",
        }
    existing = next(
        (
            item
            for item in demo_data.REFUNDS
            if item["order_no"] == order["order_no"]
            and item.get("status") in _ACTIVE_STATUSES
        ),
        None,
    )
    if existing is not None:
        return {
            "created": False,
            "order_no": order["order_no"],
            "refund_no": existing["refund_no"],
            "message": "该订单已有处理中的退款申请，请勿重复提交。",
            "existing_refund": demo_data.refund_to_dict(demo_data.as_object(existing)),
            "source": "demo",
        }
    logistics = next(
        (item for item in demo_data.LOGISTICS if item["order_no"] == order["order_no"]),
        None,
    )
    eligibility = _evaluate_order(
        order_no=order["order_no"],
        status=order["status"],
        payable_amount=demo_data.money(order["payable_amount"]),
        delivered_at=logistics.get("delivered_at") if logistics else None,
        reason=reason,
        amount=amount,
    )
    if not eligibility["eligible"]:
        return {
            "created": False,
            "order_no": order["order_no"],
            "message": "订单不符合退款条件，未创建退款申请。",
            "eligibility": eligibility,
            "source": "demo",
        }
    record = {
        "id": len(demo_data.REFUNDS) + 1,
        "refund_no": refund_no,
        "order_no": order["order_no"],
        "order_id": order["id"],
        "customer_id": order["customer_id"],
        "amount": eligibility["suggested_amount"],
        "reason": reason,
        "description": description,
        "status": "pending",
        "created_at": demo_data.iso(demo_data.now()),
    }
    demo_data.REFUNDS.append(record)
    for stored in demo_data.ORDERS:
        if stored["order_no"] == order["order_no"]:
            stored["status"] = "refunding"
            break
    data = demo_data.refund_to_dict(demo_data.as_object(record))
    data.update(
        {
            "created": True,
            "order_no": order["order_no"],
            "eligibility": eligibility,
            "eta": "审核通过后 1-3 个工作日原路退回",
            "source": "demo",
        }
    )
    return data
