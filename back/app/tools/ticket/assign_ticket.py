"""工具：分配工单（写操作，高风险，需权限 ticket:write）。

数据库路径写入 ticket_assignments 与 ticket_logs。

核心流程：
1. 参数与权限校验（@tool / ToolManager）
校验入参与权限
由工具 Schema 校验 ticket_no、assignee_id 必填，ToolManager 校验 ticket:write 权限并触发高风险审批。

2. 数据库访问（session_scope / Ticket / User）
查询工单与处理人
按工单号查询 Ticket 并记录原处理人，调用 TicketService(session).assign 校验处理人并写入分配记录与日志。

3. 演示数据回退（demo_data.find_ticket / TICKETS）
降级更新内存数据
数据库不可用或未找到时更新演示工单的处理人、状态与分配备注。

4. 标准结果返回（assign_ticket）
输出分配结果
返回 assigned、工单数据、previous_assignee_id、assignee_id、assignee_name 与 source 等字段。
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


# 分配工单工具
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
    """分配工单，返回分配结果。

    参数：
        ticket_no：工单号（必填）。
        assignee_id：处理人用户ID（必填）。
        note：分配备注（可选）。
    返回分配是否成功、处理人信息与工单最新数据。
    """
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
            previous_assignee = ticket.assignee_id
            # 调用工单服务完成分配（会校验处理人并写日志）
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

    # 数据库不可用或未找到时回退演示数据
    record = demo_data.find_ticket(ticket_no=ticket_no)
    if record is None:
        return {
            "assigned": False,
            "ticket_no": ticket_no,
            "message": "未找到该工单。",
            "source": "demo",
        }
    previous = record.get("assignee_id")
    # 更新演示数据中的工单处理人与状态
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
