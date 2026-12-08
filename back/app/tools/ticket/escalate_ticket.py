"""工具：升级工单（写操作，高风险，需权限 ticket:write）。"""

from __future__ import annotations

from app.database.postgres.connection import session_scope
from app.harness.tool_manager.tool_schema import tool
from app.schemas.ticket import TicketEscalateRequest
from app.services.ticket_service import TicketService


@tool(
    name="escalate_ticket",
    description="升级工单：提升优先级并转交主管处理",
    parameters={
        "type": "object",
        "properties": {
            "ticket_no": {"type": "string", "description": "工单号"},
            "reason": {"type": "string", "description": "升级原因"},
        },
        "required": ["ticket_no", "reason"],
        "additionalProperties": False,
    },
    permission="ticket:write",
    risk_level="high",
    tags=["ticket", "write", "escalate"],
)
def escalate_ticket(ticket_no: str, reason: str) -> dict:
    """按工单号升级工单，返回最新状态与优先级。"""
    with session_scope() as session:
        service = TicketService(session)
        ticket = service.get_ticket_by_no(ticket_no)
        updated = service.escalate(
            ticket.id, TicketEscalateRequest(reason=reason), operator_id=None
        )
        return {
            "ticket_no": updated.ticket_no,
            "status": updated.status,
            "priority": updated.priority,
        }


__all__ = ["escalate_ticket"]
