"""工具：升级工单（写操作，高风险，需权限 ticket:write）。

核心流程：
1. 参数与权限校验（@tool / ToolManager）
校验入参与权限
由工具 Schema 校验 ticket_no、reason 必填，ToolManager 校验 ticket:write 权限并触发高风险审批。

2. 数据库访问与定位（session_scope / TicketService.get_ticket_by_no）
查询工单
在数据库会话中通过 TicketService(session).get_ticket_by_no 按工单号定位工单。

3. 升级处理（TicketService.escalate）
提升优先级并转交
调用 service.escalate 传入 TicketEscalateRequest(reason=reason) 提升工单优先级并转交主管处理。

4. 标准结果返回（escalate_ticket）
输出最新状态
返回包含 ticket_no、status 与 priority 的字典。
"""

from __future__ import annotations

from app.database.postgres.connection import session_scope
from app.harness.tool_manager.tool_schema import tool
from app.schemas.ticket import TicketEscalateRequest
from app.services.ticket_service import TicketService


# 升级工单工具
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
    """按工单号升级工单，返回最新状态与优先级。

    参数：
        ticket_no：工单号（必填）。
        reason：升级原因（必填）。
    提升工单优先级并转交主管处理。
    """
    with session_scope() as session:
        service = TicketService(session)
        # 先按工单号定位工单，再执行升级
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
