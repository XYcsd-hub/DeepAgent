"""工具：查询订单详情（只读，需权限 order:read）。

使用 orders + order_items + payments + logistics；
支持订单号、客户ID和关键词查询。
数据库优先查询，数据库不可用或查不到时回退 ``demo_data`` 演示数据。
输入订单号、客户ID或关键词；输出订单基本信息、商品明细、支付记录、
物流信息与状态时间线。

核心流程：
1. 参数校验（get_order）
检查查询条件
校验 order_no、customer_id、keyword 至少提供一个，否则直接返回 found=False 与提示信息。

2. 数据库查询（session_scope / Order / Logistics / OrderItem / Payment）
读取订单及关联数据
按 customer_id 做硬性数据隔离并匹配订单条件，查询最近物流、商品明细和支付记录，调用 demo_data.order_to_dict 与 build_order_timeline 组装订单详情。

3. 演示数据回退（demo_data.find_order / demo_order_detail）
降级兜底
数据库不可用或查不到订单时，回退到 demo_data 演示数据中按订单号、客户ID或关键词匹配订单并组装详情。

4. 结果返回（get_order）
输出标准字典
返回包含 found、source 与订单详情的统一字典，未命中时返回 found=False 及提示信息。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import or_, select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Logistics, Order, OrderItem, Payment
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)


# 查询订单详情工具
@tool(
    name="get_order",
    description=(
        "查询订单详情：订单号、状态、金额、商品明细、收货地址、物流单号与状态时间线。"
        "用户说“我的订单”“查一下我的单子”但没提供单号时，传入 customer_id；"
        "也可以传 keyword 按订单号/备注/地址模糊查询。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "order_no": {"type": "string", "description": "订单号，例如 ORD202611280001"},
            "customer_id": {
                "type": "integer",
                "description": "客户ID，用户未提供订单号时按客户查询最近订单",
            },
            "keyword": {
                "type": "string",
                "description": "订单关键词：订单号、备注、收货地址片段",
            },
        },
        "additionalProperties": False,
    },
    permission="order:read",
    risk_level="low",
    tags=["order", "read"],
)
def get_order(
    order_no: str | None = None,
    customer_id: int | None = None,
    keyword: str | None = None,
) -> dict[str, Any]:
    """查询订单，返回 dict；查不到时返回 found=False 与提示。

    参数：
        order_no：订单号（可选）。
        customer_id：客户ID（可选，未提供订单号时查询该客户最近订单）。
        keyword：订单关键词（可选，匹配订单号、备注或收货地址片段）。
    返回订单详情、商品明细、支付记录、物流信息与状态时间线。
    """
    # 至少提供一个查询条件，否则直接提示
    if not order_no and customer_id is None and not keyword:
        return {
            "found": False,
            "message": "请提供订单号，或告诉我您的客户ID，我帮您查询最近的订单。",
            "source": "demo",
        }
    try:
        # 优先通过数据库查询
        with session_scope() as session:
            # 数据隔离：customer_id 是硬性范围，任何查询条件都不能越过它
            stmt = select(Order)
            if customer_id is not None:
                stmt = stmt.where(Order.customer_id == int(customer_id))
            if order_no:
                stmt = stmt.where(Order.order_no == order_no.strip())
            elif customer_id is None:
                # 仅传关键词时，对订单号、备注、收货地址做模糊匹配
                like = f"%{keyword}%"
                stmt = stmt.where(
                    or_(
                        Order.order_no.like(like),
                        Order.remark.like(like),
                        Order.shipping_address.like(like),
                    )
                )
            order = (
                session.execute(stmt.order_by(Order.id.desc()))
                .scalars()
                .first()
            )
            if order is None:
                raise LookupError("订单不存在")
            # 查询最近一条物流记录
            logistics = (
                session.execute(
                    select(Logistics)
                    .where(Logistics.order_id == order.id)
                    .order_by(Logistics.id.desc())
                )
                .scalars()
                .first()
            )
            # 查询订单商品明细
            items = list(
                session.execute(
                    select(OrderItem)
                    .where(OrderItem.order_id == order.id)
                    .order_by(OrderItem.id)
                )
                .scalars()
                .all()
            )
            # 查询订单支付记录
            payments = list(
                session.execute(
                    select(Payment)
                    .where(Payment.order_id == order.id)
                    .order_by(Payment.id)
                )
                .scalars()
                .all()
            )
            # 组装订单字典并补充状态时间线
            data = demo_data.order_to_dict(
                order,
                items=items,
                payments=payments,
                logistics=logistics,
                timeline=demo_data.build_order_timeline(
                    order.order_status,
                    created_at=order.created_at,
                    logistics=logistics,
                ),
            )
            data["found"] = True
            data["source"] = "database"
            logger.info("get_order 命中数据库: order_no=%s", order.order_no)
            return data
    except Exception as exc:  # noqa: BLE001 - 数据库不可用时降级
        logger.warning("get_order 查询数据库失败，使用演示数据: %s", exc)

    # 数据库不可用或未找到时回退演示数据
    order = demo_data.find_order(
        order_no=order_no, customer_id=customer_id, keyword=keyword
    )
    if order is None:
        return {
            "found": False,
            "message": "没有找到匹配的订单，请核对订单号后再试，或提供下单手机号。",
            "source": "demo",
        }
    data = demo_data.demo_order_detail(order)
    data["found"] = True
    return data
