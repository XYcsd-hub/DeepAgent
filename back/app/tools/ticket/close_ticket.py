"""工具：关闭工单（写操作，高风险，需权限 ticket:write）。

数据库路径写入 ticket_logs 记录关闭操作与处理结论。

核心流程：
1. 参数与权限校验（@tool / ToolManager）
校验入参与权限
由工具 Schema 校验 ticket_no、resolution 必填，ToolManager 校验 ticket:write 权限并触发高风险审批。

2. 数据库访问（session_scope / Ticket / TicketService）
关闭工单
按工单号查询 Ticket，调用 TicketService(session).close_ticket 传入 TicketCloseRequest 关闭工单并写入 ticket_logs。

3. 演示数据回退（demo_data.find_ticket / TICKETS）
降级关闭内存工单
数据库不可用或未找到时检查工单状态，更新演示工单为 closed 并补充解决时间、关闭时间与解决说明。

4. 标准结果返回（close_ticket）
输出关闭结果
返回 closed、previous_status、resolution、工单最新数据与 source 等字段，已关闭时返回提示。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.core.exceptions import AppException
from app.database.postgres.connection import session_scope
from app.database.postgres.models import Ticket
from app.harness.tool_manager.tool_schema import tool
from app.schemas.ticket import TicketCloseRequest
from app.services.ticket_service import TicketService
from app.tools import demo_data

logger = logging.getLogger(__name__)


# 关闭工单工具
@tool(
    name="close_ticket",
    description=(
        "关闭工单并记录解决方案与关闭时间。属于写操作，需要 ticket:write 权限；"
        "用于客户问题已解决、回访确认后闭环。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "ticket_no": {"type": "string", "description": "工单号（必填）"},
            "resolution": {"type": "string", "description": "解决方案/处理结果说明（必填）"},
            "note": {"type": "string", "description": "关闭备注"},
        },
        "required": ["ticket_no", "resolution"],
        "additionalProperties": False,
    },
    permission="ticket:write",
    risk_level="high",
    tags=["ticket", "write", "close"],
)
def close_ticket(
    ticket_no: str, resolution: str, note: str | None = None
) -> dict[str, Any]:
    """关闭工单，返回关闭结果。

    参数：
        ticket_no：工单号（必填）。
        resolution：解决方案/处理结果说明（必填）。
        note：关闭备注（可选）。
    返回关闭是否成功、关闭前状态与工单最新数据。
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
            previous_status = ticket.status
            # 调用工单服务关闭工单并写入 ticket_logs
            try:
                ticket = TicketService(session).close_ticket(
                    ticket.id,
                    TicketCloseRequest(resolution=resolution, remark=note),
                )
            except AppException as exc:
                return {
                    "closed": False,
                    "ticket_no": ticket.ticket_no,
                    "message": exc.message,
                    "ticket": demo_data.ticket_to_dict(ticket),
                    "source": "database",
                }
            data = demo_data.ticket_to_dict(ticket)
            data.update(
                {
                    "closed": True,
                    "previous_status": previous_status,
                    "resolution": resolution,
                    "source": "database",
                }
            )
            return data
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("close_ticket 数据库操作失败，回退演示数据: %s", exc)

    # 数据库不可用或未找到时回退演示数据
    record = demo_data.find_ticket(ticket_no=ticket_no)
    if record is None:
        return {
            "closed": False,
            "ticket_no": ticket_no,
            "message": "未找到该工单。",
            "source": "demo",
        }
    if record["status"] == "closed":
        return {
            "closed": False,
            "ticket_no": record["ticket_no"],
            "message": "工单已关闭，无需重复操作。",
            "ticket": demo_data.ticket_to_dict(demo_data.as_object(record)),
            "source": "demo",
        }
    previous_status = record["status"]
    # 更新演示数据中的工单状态、时间与描述
    for stored in demo_data.TICKETS:
        if stored["ticket_no"] == record["ticket_no"]:
            stored["status"] = "closed"
            stored["resolved_at"] = stored.get("resolved_at") or demo_data.iso(
                demo_data.now()
            )
            stored["closed_at"] = demo_data.iso(demo_data.now())
            stored["description"] = (
                f"{stored['description']}\n[解决方案] {resolution}"
                + (f"\n[关闭备注] {note}" if note else "")
            )
            record = stored
            break
    data = demo_data.ticket_to_dict(demo_data.as_object(record))
    data.update(
        {
            "closed": True,
            "previous_status": previous_status,
            "resolution": resolution,
            "source": "demo",
            "note": "当前为演示数据模式，修改仅在本次进程内生效。",
        }
    )
    return data
