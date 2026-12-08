"""工具：修改订单（写操作，高风险，需权限 order:write）。

24 表中 orders 只提供 shipping_address（字符串）与 remark 可修改字段；
receiver_name / receiver_phone 没有对应列，已移除。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Order
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)

_EDITABLE_STATUS = {"pending_payment", "paid"}


@tool(
    name="modify_order",
    description=(
        "修改未发货订单的收货地址或备注。"
        "属于写操作，需要 order:write 权限；已发货订单不能修改地址，需引导改派或拒收。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "order_no": {"type": "string", "description": "订单号（必填）"},
            "shipping_address": {
                "type": "string",
                "description": "新的收货地址（完整地址文本）",
            },
            "remark": {"type": "string", "description": "新的订单备注"},
        },
        "required": ["order_no"],
        "additionalProperties": False,
    },
    permission="order:write",
    risk_level="high",
    tags=["order", "write"],
)
def modify_order(
    order_no: str,
    shipping_address: str | None = None,
    remark: str | None = None,
) -> dict[str, Any]:
    """修改订单信息，返回修改前后的对比。"""
    updates: dict[str, Any] = {}
    if shipping_address is not None:
        updates["shipping_address"] = shipping_address
    if remark is not None:
        updates["remark"] = remark
    if not updates:
        return {
            "modified": False,
            "order_no": order_no,
            "message": "请提供需要修改的字段（shipping_address/remark）。",
        }

    try:
        with session_scope() as session:
            order = (
                session.execute(select(Order).where(Order.order_no == order_no.strip()))
                .scalars()
                .first()
            )
            if order is None:
                raise LookupError("订单不存在")
            if order.order_status not in _EDITABLE_STATUS:
                return {
                    "modified": False,
                    "order_no": order.order_no,
                    "order_status": order.order_status,
                    "message": "订单已发货或已结束，无法直接修改。可联系快递改派，或拒收后重新下单。",
                    "source": "database",
                }
            before = {
                "shipping_address": order.shipping_address,
                "remark": order.remark,
            }
            for field, value in updates.items():
                setattr(order, field, value)
            session.flush()
            after = {
                "shipping_address": order.shipping_address,
                "remark": order.remark,
            }
            return {
                "modified": True,
                "order_no": order.order_no,
                "order_status": order.order_status,
                "before": before,
                "after": after,
                "changed_fields": list(updates.keys()),
                "source": "database",
            }
    except Exception as exc:  # noqa: BLE001
        if isinstance(exc, LookupError):
            logger.info("modify_order 演示回退：%s", exc)
        else:
            logger.warning("modify_order 数据库操作失败，回退演示数据: %s", exc)

    order = demo_data.find_order(order_no=order_no)
    if order is None:
        return {
            "modified": False,
            "order_no": order_no,
            "message": "未找到该订单。",
            "source": "demo",
        }
    if order["status"] not in _EDITABLE_STATUS:
        return {
            "modified": False,
            "order_no": order["order_no"],
            "order_status": order["status"],
            "message": "订单已发货或已结束，无法直接修改。可联系快递改派，或拒收后重新下单。",
            "source": "demo",
        }
    before = {
        "shipping_address": order.get("shipping_address"),
        "remark": order.get("remark"),
    }
    for stored in demo_data.ORDERS:
        if stored["order_no"] == order["order_no"]:
            stored.update(updates)
            break
    after = {
        "shipping_address": updates.get("shipping_address", before["shipping_address"]),
        "remark": updates.get("remark", before["remark"]),
    }
    return {
        "modified": True,
        "order_no": order["order_no"],
        "order_status": order["status"],
        "before": before,
        "after": after,
        "changed_fields": list(updates.keys()),
        "source": "demo",
        "note": "当前为演示数据模式，修改仅在本次进程内生效。",
    }
