"""工具：创建工单（写操作，高风险，需权限 ticket:write）。

数据库路径使用 tickets 规范字段；SLA 时限只作为响应提示计算，不落库。

核心流程：
1. 参数归一化与权限校验（@tool / ToolManager）
校验入参并生成工单号
由工具 Schema 校验 title、description 必填，ToolManager 校验 ticket:create 权限；归一化 priority、source，依据 _SLA_HOURS 计算响应时限并生成 ticket_no。

2. 数据库访问与归属校验（session_scope / Order / Customer）
校验订单与客户
按 order_no 解析关联订单并校验订单归属客户，必要时由订单反查 customer_id，再确认客户存在。

3. 创建工单（TicketService.create_ticket）
写入工单
调用 TicketService(session).create_ticket 传入 TicketCreate 创建工单，异常时返回失败信息。

4. 演示数据回退（demo_data.TICKETS）
降级写入内存数据
数据库不可用或失败时在演示工单列表追加 open 状态记录，并附带 SLA 提示。

5. 标准结果返回（create_ticket）
输出工单信息
返回 created、工单数据、order_no、sla_hours、sla_text 与 source 等字段。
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

# 不同优先级对应的建议响应时限（小时）
_SLA_HOURS = {"urgent": 1, "high": 4, "normal": 24, "low": 48}
# 允许的工单来源
_VALID_SOURCES = {"manual", "complaint", "chat"}


# 创建工单工具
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
    """创建工单，返回工单详情与建议响应时限。

    参数：
        title：工单标题（必填）。
        description：问题详细描述（必填）。
        customer_id：客户ID（可选，可由订单反查）。
        order_no：关联订单号（可选）。
        ticket_type：工单类型，默认 other。
        priority：优先级，默认 normal。
        source：来源，默认 chat。
    返回工单号、状态、优先级与建议响应时限。
    """
    # 归一化优先级与来源，并生成工单号
    priority = priority if priority in _SLA_HOURS else "normal"
    sla_hours = _SLA_HOURS[priority]
    source = source if source in _VALID_SOURCES else "manual"
    ticket_no = f"TK{demo_data.now().strftime('%Y%m%d')}{uuid.uuid4().hex[:4].upper()}"

    try:
        # 优先走数据库路径
        with session_scope() as session:
            order_id = None
            # 根据订单号解析关联订单，并校验订单归属客户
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
            # 没有有效客户则无法创建工单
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

    # 数据库不可用时回退演示数据，直接在内存列表追加记录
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
