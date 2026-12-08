"""工具：创建投诉（写操作，中风险，需权限 complaint:create）。"""

from __future__ import annotations

from app.database.postgres.connection import session_scope
from app.harness.tool_manager.tool_schema import tool
from app.schemas.complaint import ComplaintCreate
from app.services.complaint_service import ComplaintService


@tool(
    name="create_complaint",
    description="为客户创建投诉记录：登记诉求并自动分类、判断严重程度",
    parameters={
        "type": "object",
        "properties": {
            "customer_id": {"type": "integer", "description": "客户 ID（由会话上下文提供）"},
            "complaint_content": {"type": "string", "description": "投诉内容"},
            "order_id": {"type": "integer", "description": "关联订单 ID，可选"},
            "complaint_type": {
                "type": "string",
                "description": "投诉分类，留空自动识别",
            },
        },
        "required": ["customer_id", "complaint_content"],
        "additionalProperties": False,
    },
    permission="complaint:create",
    risk_level="medium",
    tags=["complaint", "write", "create"],
)
def create_complaint(
    customer_id: int,
    complaint_content: str,
    order_id: int | None = None,
    complaint_type: str | None = None,
) -> dict:
    """创建投诉并返回编号、分类与严重程度。"""
    with session_scope() as session:
        complaint = ComplaintService(session).create_complaint(
            ComplaintCreate(
                customer_id=customer_id,
                complaint_content=complaint_content,
                order_id=order_id,
                complaint_type=complaint_type,
            )
        )
        return {
            "complaint_id": complaint.id,
            "complaint_no": complaint.complaint_no,
            "complaint_type": complaint.complaint_type,
            "severity": complaint.severity,
            "status": complaint.status,
        }


__all__ = ["create_complaint"]
