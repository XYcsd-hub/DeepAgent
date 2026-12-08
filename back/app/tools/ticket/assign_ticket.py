"""工具：分配工单（写操作，高风险，需权限 ticket:write）。

数据库路径写入 ticket_assignments 与 ticket_logs。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.core.exceptions import AppException
from app.database.postgres.connection import session_scope
from app.database.postgres.models import Ticket, User
from app.harness.tool_manager.tool_schema import tool
from app.schemas.ticket import TicketAssignRequest
from app.services.ticket_service import TicketService
from app.tools import demo_data

logger = logging.getLogger(__name__)


@tool(
    name="assign_ticket",
    description=(
        "把工单分配给指定客服处理人，并把状态更新为 assigned。"
        "属于写操作，需要 ticket:write 权限；用于工单流转与责任人落实。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "ticket_no": {"type": "string", "description": "工单号（必填）"},
            "assignee_id": {"type": "integer", "description": "处理人用户ID（必填）"},
            "note": {"type": "string", "description": "分配备注"},
        },
        "required": ["ticket_no", "assignee_id"],
        "additionalProperties": False,
    },
    permission="ticket:write",
    risk_level="high",
    tags=["ticket", "write", "assign"],
)
def assign_ticket(
    ticket_no: str, assignee_id: int, note: str | None = None
) -> dict[str, Any]:
    """分配工单，返回分配结果。"""
    try:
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
            previous_assignee = ticket.assignee_id
            try:
                ticket = TicketService(session).assign(
                    ticket.id,
                    TicketAssignRequest(
                        assignee_id=int(assignee_id),
                        assign_reason=note,
                    ),
                )
            except AppException as exc:
                return {
                    "assigned": False,
                    "ticket_no": ticket.ticket_no,
                    "message": exc.message,
                    "source": "database",
                }
            assignee = session.get(User, int(assignee_id))
            data = demo_data.ticket_to_dict(ticket)
            data.update(
                {
                    "assigned": True,
                    "previous_assignee_id": previous_assignee,
                    "assignee_id": assignee.id if assignee is not None else int(assignee_id),
                    "assignee_name": (
                        assignee.username if assignee is not None else f"用户{assignee_id}"
                    ),
                    "source": "database",
                }
            )
            return data
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("assign_ticket 数据库操作失败，回退演示数据: %s", exc)

    record = demo_data.find_ticket(ticket_no=ticket_no)
    if record is None:
        return {
            "assigned": False,
            "ticket_no": ticket_no,
            "message": "未找到该工单。",
            "source": "demo",
        }
    previous = record.get("assignee_id")
    for stored in demo_data.TICKETS:
        if stored["ticket_no"] == record["ticket_no"]:
            stored["assignee_id"] = int(assignee_id)
            if stored["status"] == "open":
                stored["status"] = "assigned"
            if note:
                stored["description"] = f"{stored['description']}\n[分配备注] {note}"
            record = stored
            break
    data = demo_data.ticket_to_dict(demo_data.as_object(record))
    data.update(
        {
            "assigned": True,
            "previous_assignee_id": previous,
            "assignee_id": int(assignee_id),
            "assignee_name": f"客服{assignee_id}",
            "source": "demo",
            "note": "当前为演示数据模式，修改仅在本次进程内生效。",
        }
    )
    return data
