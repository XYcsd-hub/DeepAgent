"""工具：更新工单（写操作，高风险，需权限 ticket:write）。

数据库路径使用 tickets 规范字段，并写入 ticket_logs。

核心流程：
1. 参数收集与权限校验（@tool / ToolManager）
整理更新字段
收集 status、priority、ticket_type、description 等非空更新字段，ToolManager 校验 ticket:write 权限并触发高风险审批。

2. 数据库访问（session_scope / Ticket）
查询并更新工单
按工单号查询 Ticket，将 note 追加到描述，有更新字段时调用 TicketService(session).update_ticket 持久化。

3. 演示数据回退（demo_data.find_ticket / TICKETS）
降级更新内存工单
数据库不可用或未找到时映射 ticket_type 为 category，更新演示工单字段、备注及 resolved_at/closed_at 时间。

4. 标准结果返回（update_ticket）
输出更新结果
返回 updated、previous_status、changed_fields、工单最新数据与 source 等字段，无更新字段时也返回当前详情。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.core.constants import TicketStatus
from app.core.exceptions import AppException
from app.database.postgres.connection import session_scope
from app.database.postgres.models import Ticket
from app.harness.tool_manager.tool_schema import tool
from app.schemas.ticket import TicketUpdate
from app.services.ticket_service import TicketService
from app.tools import demo_data

logger = logging.getLogger(__name__)


# 更新工单工具
@tool(
    name="update_ticket",
    description=(
        "更新工单状态/优先级/类型/描述，或追加处理备注。属于写操作，需要 ticket:write 权限。"
        "只传 ticket_no 时返回工单当前详情，可用于查询工单进度。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "ticket_no": {"type": "string", "description": "工单号（必填）"},
            "status": {
                "type": "string",
                "enum": list(TicketStatus.ALL),
                "description": "新状态：open/assigned/in_progress/pending_customer/resolved/closed",
            },
            "priority": {
                "type": "string",
                "enum": ["low", "normal", "high", "urgent"],
                "description": "新优先级",
            },
            "ticket_type": {"type": "string", "description": "新的工单类型"},
            "description": {"type": "string", "description": "覆盖工单描述"},
            "note": {"type": "string", "description": "追加处理备注到工单描述"},
        },
        "required": ["ticket_no"],
        "additionalProperties": False,
    },
    permission="ticket:write",
    risk_level="high",
    tags=["ticket", "write", "update"],
)
def update_ticket(
    ticket_no: str,
    status: str | None = None,
    priority: str | None = None,
    ticket_type: str | None = None,
    description: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """更新工单；无更新字段时返回当前工单。

    参数：
        ticket_no：工单号（必填）。
        status / priority / ticket_type / description：需要更新的字段（可选）。
        note：追加处理备注到工单描述（可选）。
    返回是否发生更新、更新前状态、变更字段与工单最新数据。
    """
    # 收集非空更新字段
    updates: dict[str, Any] = {}
    if status is not None:
        updates["status"] = status
    if priority is not None:
        updates["priority"] = priority
    if ticket_type is not None:
        updates["ticket_type"] = ticket_type
    if description is not None:
        updates["description"] = description

    try:
        # 优先走数据库路径
        with session_scope() as session:
            ticket = (
                session.execute(
                    select(Ticket).where(Ticket.ticket_no == ticket_no.strip())
                )
                .scalars()
                .first()
            )
            if ticket is None:
                raise LookupError("工单不存在")
            previous_status = ticket.status
            # 追加处理备注到描述
            if note:
                base = updates.get("description") or ticket.description or ""
                updates["description"] = f"{base}\n[处理备注] {note}"
            # 仅在有更新字段时调用服务更新
            if updates:
                try:
                    ticket = TicketService(session).update_ticket(
                        ticket.id, TicketUpdate(**updates)
                    )
                except AppException as exc:
                    return {
                        "updated": False,
                        "ticket_no": ticket.ticket_no,
                        "message": exc.message,
                        "source": "database",
                    }
            data = demo_data.ticket_to_dict(ticket)
            data.update(
                {
                    "updated": bool(updates),
                    "previous_status": previous_status,
                    "changed_fields": list(updates.keys()),
                    "source": "database",
                }
            )
            return data
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("update_ticket 数据库操作失败，回退演示数据: %s", exc)

    # 数据库不可用或未找到时回退演示数据
    record = demo_data.find_ticket(ticket_no=ticket_no)
    if record is None:
        return {
            "updated": False,
            "ticket_no": ticket_no,
            "message": "未找到该工单。",
            "source": "demo",
        }
    previous_status = record["status"]
    demo_updates = dict(updates)
    # 演示数据中工单类型字段名为 category
    if "ticket_type" in demo_updates:
        demo_updates["category"] = demo_updates.pop("ticket_type")
    # 更新演示数据中的工单字段与状态时间
    for stored in demo_data.TICKETS:
        if stored["ticket_no"] == record["ticket_no"]:
            stored.update(demo_updates)
            if note:
                stored["description"] = f"{stored['description']}\n[处理备注] {note}"
            if status == "resolved":
                stored["resolved_at"] = demo_data.iso(demo_data.now())
            if status == "closed":
                stored["closed_at"] = demo_data.iso(demo_data.now())
                stored["resolved_at"] = stored.get("resolved_at") or demo_data.iso(
                    demo_data.now()
                )
            record = stored
            break
    data = demo_data.ticket_to_dict(demo_data.as_object(record))
    data.update(
        {
            "updated": bool(updates) or bool(note),
            "previous_status": previous_status,
            "changed_fields": list(updates.keys()) + (["note"] if note else []),
            "source": "demo",
        }
    )
    return data
