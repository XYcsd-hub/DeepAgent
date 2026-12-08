"""工具：查询客户资料（只读）。

数据库优先查询 customers + customer_memberships + orders；
数据库不可用或查不到时回退 ``demo_data`` 演示数据。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import func, or_, select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Customer, CustomerMembership, Order
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)


@tool(
    name="get_customer_info",
    description=(
        "查询客户基本资料、会员信息、累计消费和最近订单。"
        "支持客户ID、手机号或姓名关键词；用于客服了解客户背景。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "customer_id": {"type": "integer", "description": "客户ID，例如 1"},
            "phone": {"type": "string", "description": "客户手机号"},
            "keyword": {"type": "string", "description": "客户姓名 / 客户编号关键词"},
        },
        "additionalProperties": False,
    },
    permission="customer:read",
    risk_level="low",
    tags=["customer", "read"],
)
def get_customer_info(
    customer_id: int | None = None,
    phone: str | None = None,
    keyword: str | None = None,
) -> dict[str, Any]:
    """查询客户资料，返回 dict。"""
    if customer_id is None and not phone and not keyword:
        return {
            "found": False,
            "message": "请提供客户ID、手机号或姓名，我再帮您查询客户资料。",
            "source": "demo",
        }
    try:
        with session_scope() as session:
            stmt = select(Customer)
            if customer_id is not None:
                stmt = stmt.where(Customer.id == int(customer_id))
            elif phone:
                stmt = stmt.where(Customer.phone == phone)
            elif keyword:
                like = f"%{keyword}%"
                stmt = stmt.where(
                    or_(
                        Customer.customer_name.like(like),
                        Customer.customer_no.like(like),
                        Customer.phone.like(like),
                    )
                )
            customer = session.execute(stmt).scalars().first()
            if customer is None:
                raise LookupError("客户不存在")

            membership = session.execute(
                select(CustomerMembership).where(
                    CustomerMembership.customer_id == customer.id
                )
            ).scalar_one_or_none()
            total_spent = session.execute(
                select(func.coalesce(func.sum(Order.paid_amount), 0)).where(
                    Order.customer_id == customer.id
                )
            ).scalar_one()

            data = demo_data.customer_to_dict(customer)
            data["membership"] = demo_data.membership_to_dict(
                None,
                customer,
                membership=membership,
                total_spent=total_spent,
            )
            orders = (
                session.execute(
                    select(Order)
                    .where(Order.customer_id == customer.id)
                    .order_by(Order.id.desc())
                    .limit(5)
                )
                .scalars()
                .all()
            )
            data["recent_orders"] = [
                {
                    "order_no": order.order_no,
                    "status": order.order_status,
                    "payable_amount": demo_data.money(order.payable_amount),
                    "placed_at": demo_data.iso(order.created_at),
                }
                for order in orders
            ]
            data["found"] = True
            data["source"] = "database"
            logger.info("get_customer_info 命中数据库: customer_id=%s", customer.id)
            return data
    except Exception as exc:  # noqa: BLE001 - 无数据库时降级演示数据
        logger.warning("get_customer_info 查询数据库失败，使用演示数据: %s", exc)

    customer = demo_data.find_customer(
        customer_id=customer_id, phone=phone, keyword=keyword
    )
    if customer is None:
        return {
            "found": False,
            "message": "未找到匹配的客户，请核实客户ID、手机号或姓名。",
            "source": "demo",
        }
    entity = demo_data.as_object({**customer, "id": customer["id"]})
    data = demo_data.customer_to_dict(entity)
    data["membership"] = demo_data.membership_to_dict(
        customer.get("member_level"), entity
    )
    orders = demo_data.find_customer_orders(customer["id"])
    data["recent_orders"] = [
        {
            "order_no": order["order_no"],
            "status": order["status"],
            "payable_amount": demo_data.money(order["payable_amount"]),
            "placed_at": demo_data.iso(order.get("placed_at")),
        }
        for order in orders[:5]
    ]
    data["found"] = True
    data["source"] = "demo"
    return data
