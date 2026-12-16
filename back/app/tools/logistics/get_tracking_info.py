"""工具：查询物流轨迹（只读）。

使用 logistics 表：logistics_no / shipping_status / tracking_info（JSONB）。
支持运单号、订单号或客户ID查询。

核心流程：
1. 参数与权限校验（@tool / get_tracking_info）
校验查询条件
装饰器声明 logistics:read 权限与低风险，参数支持 tracking_no、order_no、customer_id。
三者至少提供一个，否则返回 found=False 的提示。

2. 数据库查询（session_scope / get_tracking_info）
读取物流与订单
优先按运单号匹配 logistics 记录，否则按订单号或客户ID查找最近订单及其物流。
校验订单归属避免越权，并序列化物流、订单摘要与异常分析结果。

3. 演示数据回退（demo_data.find_logistics / demo_data.demo_logistics_detail）
数据库异常时降级
数据库异常或未找到时调用 demo_data.find_logistics 按条件查找并做归属校验。
调用 demo_data.demo_logistics_detail 组装订单摘要与异常判断，标注 source 为 demo。

4. 返回标准结果（get_tracking_info）
统一输出字典
命中时返回包含 found、source、承运商、运单号、状态、轨迹事件与 abnormal_analysis 的字典。
未找到时返回 found=False 与提示信息。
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


# 查询物流轨迹工具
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
    """查询物流轨迹，返回 dict。

    参数：
        tracking_no：快递运单号（可选）。
        order_no：订单号（可选）。
        customer_id：客户ID（可选，查询该客户最近订单的物流）。
    返回承运商、运单号、状态、轨迹事件与异常分析结果。
    """
    # 至少提供一个查询条件
    if not tracking_no and not order_no and customer_id is None:
        return {
            "found": False,
            "message": "请提供运单号、订单号或客户ID，我帮您查询物流进度。",
            "source": "demo",
        }
    try:
        # 优先通过数据库查询
        with session_scope() as session:
            logistics = None
            order = None
            # 1. 优先按运单号直接匹配物流记录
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
            # 2. 否则按订单号/客户ID找到订单，再查其最近一条物流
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
            # 校验订单归属，避免通过运单号越权查询他人物流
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
            # 附加订单摘要与异常分析
            data["abnormal_analysis"] = demo_data.analyze_logistics_abnormal(data)
            data["found"] = True
            data["source"] = "database"
            logger.info("get_tracking_info 命中数据库: logistics_no=%s", logistics.logistics_no)
            return data
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("get_tracking_info 查询数据库失败，回退演示数据: %s", exc)

    # 数据库不可用或未找到时回退演示数据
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
