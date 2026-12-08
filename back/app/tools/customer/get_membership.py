"""工具：查询会员信息（只读）。

数据库优先读取 customer_memberships；数据库不可用时使用演示数据。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import func, select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Customer, CustomerMembership, Order
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)


@tool(
    name="get_membership",
    description=(
        "查询客户会员等级与权益（折扣、包邮门槛、积分倍率、升级条件）。"
        "支持客户ID或手机号；用于回答会员权益、积分、升级等问题。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "customer_id": {"type": "integer", "description": "客户ID"},
            "phone": {"type": "string", "description": "客户手机号"},
        },
        "additionalProperties": False,
    },
    permission="customer:read",
    risk_level="low",
    tags=["customer", "membership", "read"],
)
def get_membership(
    customer_id: int | None = None, phone: str | None = None
) -> dict[str, Any]:
    """查询会员信息。"""
    if customer_id is None and not phone:
        return {
            "found": False,
            "message": "请提供客户ID或手机号，我帮您查询会员权益。",
            "levels": demo_data.MEMBERSHIPS,
            "source": "demo",
        }
    try:
        with session_scope() as session:
            stmt = select(Customer)
            if customer_id is not None:
                stmt = stmt.where(Customer.id == int(customer_id))
            else:
                stmt = stmt.where(Customer.phone == phone)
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
            info = demo_data.membership_to_dict(
                None,
                customer,
                membership=membership,
                total_spent=total_spent,
            )
            info.update({"found": True, "source": "database"})
            return info
    except Exception as exc:  # noqa: BLE001
        logger.warning("get_membership 查询数据库失败，使用演示数据: %s", exc)

    customer = demo_data.find_customer(customer_id=customer_id, phone=phone)
    if customer is None:
        return {
            "found": False,
            "message": "未找到该客户的会员信息。",
            "levels": demo_data.MEMBERSHIPS,
            "source": "demo",
        }
    info = demo_data.membership_to_dict(customer.get("member_level"), customer)
    info.update({"found": True, "source": "demo"})
    return info
