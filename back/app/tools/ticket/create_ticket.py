"""工具：创建工单（写操作，高风险，需权限 ticket:write）。

数据库路径使用 tickets 规范字段；SLA 时限只作为响应提示计算，不落库。
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import select

from app.core.exceptions import AppException
from app.database.postgres.connection import session_scope
from app.database.postgres.models import Customer, Order
from app.harness.tool_manager.tool_schema import tool
from app.schemas.ticket import TicketCreate
from app.services.ticket_service import TicketService
from app.tools import demo_data

logger = logging.getLogger(__name__)

_SLA_HOURS = {"urgent": 1, "high": 4, "normal": 24, "low": 48}
_VALID_SOURCES = {"manual", "complaint", "chat"}


@tool(
    name="create_ticket",
    description=(
        "创建客服工单，登记客户问题并给出建议响应时限。属于写操作，需要 ticket:write 权限。"
        "返回工单号、优先级与处理时限；适用于需要跨部门跟进的问题。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "工单标题（必填）"},
            "description": {"type": "string", "description": "问题详细描述（必填）"},
            "customer_id": {"type": "integer", "description": "客户ID"},
            "order_no": {"type": "string", "description": "关联订单号"},
            "ticket_type": {
                "type": "string",
                "description": "工单类型：order/refund/logistics/quality/service/invoice/other",
            },
            "priority": {
                "type": "string",
                "enum": ["low", "normal", "high", "urgent"],
                "description": "优先级，默认 normal",
            },
            "source": {"type": "string", "description": "来源：chat/manual，默认 chat"},
        },
        "required": ["title", "description"],
        "additionalProperties": False,
    },
    permission="ticket:create",
    risk_level="high",
    tags=["ticket", "write", "create"],
)
def create_ticket(
    title: str,
    description: str,
    customer_id: int | None = None,
    order_no: str | None = None,
    ticket_type: str = "other",
    priority: str = "normal",
    source: str = "chat",
) -> dict[str, Any]:
    """创建工单，返回工单详情与建议响应时限。"""
    priority = priority if priority in _SLA_HOURS else "normal"
    sla_hours = _SLA_HOURS[priority]
    source = source if source in _VALID_SOURCES else "manual"
    ticket_no = f"TK{demo_data.now().strftime('%Y%m%d')}{uuid.uuid4().hex[:4].upper()}"

    try:
        with session_scope() as session:
            order_id = None
            if order_no:
                order = (
                    session.execute(
                        select(Order).where(Order.order_no == order_no.strip())
                    )
                    .scalars()
                    .first()
                )
                if order is not None:
                    if (
                        customer_id is not None
                        and int(order.customer_id) != int(customer_id)
                    ):
                        return {
                            "created": False,
                            "message": "订单不属于当前客户，无法创建关联工单。",
                            "source": "database",
                        }
                    order_id = order.id
                    if customer_id is None:
                        customer_id = order.customer_id
            if customer_id is None or session.get(Customer, int(customer_id)) is None:
                return {
                    "created": False,
                    "message": "创建工单需要关联有效客户（可提供 customer_id 或 order_no）。",
                    "source": "database",
                }
            try:
                ticket = TicketService(session).create_ticket(
                    TicketCreate(
                        title=title,
                        description=description,
                        ticket_type=ticket_type,
                        priority=priority,
                        source=source,
                        customer_id=int(customer_id),
                        order_id=order_id,
                    )
                )
            except AppException as exc:
                return {
                    "created": False,
                    "message": exc.message,
                    "source": "database",
                }
            data = demo_data.ticket_to_dict(ticket)
            data.update(
                {
                    "created": True,
                    "order_no": order_no,
                    "sla_hours": sla_hours,
                    "sla_text": f"{sla_hours} 小时内响应",
                    "source": "database",
                }
            )
            return data
    except Exception as exc:  # noqa: BLE001
        logger.warning("create_ticket 数据库操作失败，回退演示数据: %s", exc)

    demo_data.ensure_demo_allowed(ticket_no or customer_id or order_no)
    record = {
        "id": len(demo_data.TICKETS) + 1,
        "ticket_no": ticket_no,
        "title": title,
        "description": description,
        "ticket_type": ticket_type,
        "priority": priority,
        "status": "open",
        "source": source,
        "customer_id": customer_id,
        "order_no": order_no,
        "assignee_id": None,
        "created_at": demo_data.iso(demo_data.now()),
        "resolved_at": None,
        "closed_at": None,
    }
    demo_data.TICKETS.append(record)
    data = demo_data.ticket_to_dict(demo_data.as_object(record))
    data.update(
        {
            "created": True,
            "order_no": order_no,
            "sla_hours": sla_hours,
            "sla_text": f"{sla_hours} 小时内响应",
            "source": "demo",
            "note": "当前为演示数据模式，工单仅在本次进程内生效。",
        }
    )
    return data
