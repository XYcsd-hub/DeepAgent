"""工具：查询物流轨迹（只读）。

使用 logistics 表：logistics_no / shipping_status / tracking_info（JSONB）。
支持运单号、订单号或客户ID查询。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Logistics, Order
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)


@tool(
    name="get_tracking_info",
    description=(
        "查询包裹物流轨迹：承运商、运单号、当前状态、最新位置、物流事件与异常判断。"
        "支持运单号、订单号或客户ID（查询该客户最近订单的物流）。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "tracking_no": {"type": "string", "description": "快递运单号，例如 SF1234567890123"},
            "order_no": {"type": "string", "description": "订单号，例如 ORD202611290002"},
            "customer_id": {"type": "integer", "description": "客户ID，查询该客户最近订单的物流"},
        },
        "additionalProperties": False,
    },
    permission="logistics:read",
    risk_level="low",
    tags=["logistics", "read", "tracking"],
)
def get_tracking_info(
    tracking_no: str | None = None,
    order_no: str | None = None,
    customer_id: int | None = None,
) -> dict[str, Any]:
    """查询物流轨迹，返回 dict。"""
    if not tracking_no and not order_no and customer_id is None:
        return {
            "found": False,
            "message": "请提供运单号、订单号或客户ID，我帮您查询物流进度。",
            "source": "demo",
        }
    try:
        with session_scope() as session:
            logistics = None
            order = None
            if tracking_no:
                logistics = (
                    session.execute(
                        select(Logistics).where(
                            Logistics.logistics_no == tracking_no.strip()
                        )
                    )
                    .scalars()
                    .first()
                )
            if logistics is None:
                order_stmt = select(Order)
                if customer_id is not None:
                    order_stmt = order_stmt.where(Order.customer_id == int(customer_id))
                if order_no:
                    order_stmt = order_stmt.where(Order.order_no == order_no.strip())
                order = (
                    session.execute(order_stmt.order_by(Order.id.desc()))
                    .scalars()
                    .first()
                )
                if order is not None:
                    logistics = (
                        session.execute(
                            select(Logistics)
                            .where(Logistics.order_id == order.id)
                            .order_by(Logistics.id.desc())
                        )
                        .scalars()
                        .first()
                    )
            if logistics is None:
                raise LookupError("物流记录不存在")
            if order is None:
                order = session.get(Order, logistics.order_id)
            if (
                customer_id is not None
                and order is not None
                and int(order.customer_id) != int(customer_id)
            ):
                raise LookupError("无权访问该物流记录")
            data = demo_data.logistics_to_dict(logistics)
            data["order_no"] = order.order_no if order is not None else None
            data["order"] = (
                {
                    "order_no": order.order_no,
                    "order_status": order.order_status,
                    "payable_amount": demo_data.money(order.payable_amount),
                    "shipping_address": order.shipping_address,
                }
                if order is not None
                else None
            )
            data["abnormal_analysis"] = demo_data.analyze_logistics_abnormal(data)
            data["found"] = True
            data["source"] = "database"
            logger.info("get_tracking_info 命中数据库: logistics_no=%s", logistics.logistics_no)
            return data
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("get_tracking_info 查询数据库失败，回退演示数据: %s", exc)

    item = demo_data.find_logistics(
        tracking_no=tracking_no, order_no=order_no, customer_id=customer_id
    )
    if item is None:
        return {
            "found": False,
            "message": "暂时没有查到这个包裹的物流信息，请确认运单号或订单号是否正确。",
            "source": "demo",
        }
    data = demo_data.demo_logistics_detail(item)
    data["found"] = True
    return data
