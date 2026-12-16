"""工具：查询会员信息（只读）。

数据库优先读取 customer_memberships；数据库不可用时使用演示数据。

核心流程：
1. 参数与权限校验（@tool / get_membership）
校验查询条件
装饰器声明 customer:read 权限与低风险，参数支持 customer_id 或 phone。
两者至少提供一个，否则返回提示及全部会员等级。

2. 数据库查询（session_scope / get_membership）
读取客户与会员记录
按客户ID或手机号查询 customers，再读取 customer_memberships 与 orders 累计消费。
调用 demo_data.membership_to_dict 组装会员等级与权益信息。

3. 演示数据回退（demo_data.find_customer / demo_data.membership_to_dict）
数据库异常时降级
数据库异常或客户不存在时调用 demo_data.find_customer 查找演示客户。
按客户会员等级生成权益字典，标注 source 为 demo。

4. 返回标准结果（get_membership）
统一输出字典
返回包含 found、source 及会员等级、折扣、包邮门槛、积分倍率等权益字段的字典。
未找到时返回提示与 demo_data.MEMBERSHIPS 等级列表。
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


# 查询会员信息工具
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
    """查询会员信息。

    参数：
        customer_id：客户ID（可选）。
        phone：客户手机号（可选）。
    返回会员等级与权益信息；未提供条件或未找到时返回提示及全部会员等级。
    """
    # 至少提供客户ID或手机号
    if customer_id is None and not phone:
        return {
            "found": False,
            "message": "请提供客户ID或手机号，我帮您查询会员权益。",
            "levels": demo_data.MEMBERSHIPS,
            "source": "demo",
        }
    try:
        # 优先从数据库查询客户、会员记录与累计消费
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

    # 数据库不可用时回退演示数据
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
