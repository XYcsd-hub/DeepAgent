"""工具：查询投诉跟踪进度（只读，需权限 complaint:read）。"""

from __future__ import annotations

from app.database.postgres.connection import session_scope
from app.harness.tool_manager.tool_schema import tool
from app.services.complaint_service import ComplaintService


@tool(
    name="get_complaint_tracking",
    description="查询投诉关联工单的处理进度、分配记录与最新处理日志",
    parameters={
        "type": "object",
        "properties": {
            "complaint_no": {"type": "string", "description": "投诉编号"},
        },
        "required": ["complaint_no"],
        "additionalProperties": False,
    },
    permission="complaint:read",
    risk_level="low",
    tags=["complaint", "read", "tracking"],
)
def get_complaint_tracking(complaint_no: str) -> dict:
    """按投诉编号返回跟踪信息。"""
    with session_scope() as session:
        service = ComplaintService(session)
        complaint = service.get_complaint_by_no(complaint_no)
        tracking = service.get_tracking(complaint.id)
        return tracking.model_dump(mode="json")


__all__ = ["get_complaint_tracking"]
