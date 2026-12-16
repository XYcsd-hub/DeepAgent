"""工具：查询退款状态（只读，需权限 refund:read）。

支持退款单号、订单号或客户ID查询；返回退款进度、金额、审核信息与到账时效。
优先查询数据库 refunds 表并校验客户归属，数据库不可用或查不到时回退
``demo_data`` 演示数据。输入退款单号、订单号或客户ID，输出退款状态、
状态中文说明、退款金额与预计到账时间。

核心流程：
1. 参数校验（query_refund）
确认查询条件
校验 refund_no、order_no、customer_id 至少提供一个，否则返回 found=False 与提示信息。

2. 数据库访问（session_scope / Refund / Order）
查询退款记录
由 ToolManager 校验 refund:read 权限后，按退款单号、订单号或客户范围查询退款记录，并校验订单与退款记录的客户归属。

3. 业务组装（_STATUS_TEXT / demo_data.refund_to_dict）
补充状态说明
将退款记录转为字典，映射退款状态中文说明，并补充订单号、预计到账时效与 source。

4. 演示数据回退（demo_data.find_refund）
降级查询
数据库不可用或查不到时在 demo_data 演示数据中按条件匹配退款记录并组装同样结构。

5. 标准结果返回（query_refund）
输出退款状态
返回包含 found、status、status_text、退款金额、eta 与 source 的统一字典。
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

# 退款状态英文标识与中文说明的映射
_STATUS_TEXT = {
    "pending": "待审核",
    "approved": "审核通过",
    "processing": "退款处理中",
    "succeeded": "退款成功",
    "rejected": "退款被驳回",
    "failed": "退款失败",
}


# 查询退款状态工具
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
    """查询退款状态。

    参数：
        refund_no：退款单号（可选，例如 RF202612010001）。
        order_no：订单号（可选）。
        customer_id：客户ID（可选，查询最近一笔退款并校验归属）。
    返回退款状态、状态中文说明、金额与预计到账时间。
    """
    # 至少提供一个查询条件，否则直接提示
    if not refund_no and not order_no and customer_id is None:
        return {
            "found": False,
            "message": "请提供退款单号、订单号或客户ID，我帮您查询退款进度。",
            "source": "demo",
        }
    try:
        # 优先通过数据库查询
        with session_scope() as session:
            stmt = select(Refund)
            # 若传了客户ID，先按客户范围过滤
            if customer_id is not None:
                stmt = stmt.where(Refund.customer_id == int(customer_id))
            if refund_no:
                stmt = stmt.where(Refund.refund_no == refund_no.strip())
            elif order_no:
                # 按订单号查询时先定位订单并校验归属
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
            # 再次校验退款记录归属，防止越权查询他人退款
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

    # 数据库不可用或未找到时回退演示数据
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
