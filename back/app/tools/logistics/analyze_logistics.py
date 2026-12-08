"""工具：物流状态分析与异常建议（只读，需权限 logistics:read）。"""

from __future__ import annotations

from app.core.exceptions import BusinessError
from app.database.postgres.connection import session_scope
from app.harness.tool_manager.tool_schema import tool
from app.services.logistics_service import LogisticsService


@tool(
    name="analyze_logistics",
    description="分析物流状态是否异常（延误/停滞/丢件），并给出处理建议",
    parameters={
        "type": "object",
        "properties": {
            "logistics_no": {"type": "string", "description": "运单号，可留空改用订单号"},
            "order_no": {"type": "string", "description": "订单号，可留空改用运单号"},
        },
        "required": [],
        "additionalProperties": False,
    },
    permission="logistics:read",
    risk_level="low",
    tags=["logistics", "read", "analysis"],
)
def analyze_logistics(
    logistics_no: str | None = None, order_no: str | None = None
) -> dict:
    """按运单号或订单号分析物流状态。"""
    reference = (logistics_no or order_no or "").strip()
    if not reference:
        raise BusinessError("请提供 logistics_no 或 order_no")
    with session_scope() as session:
        service = LogisticsService(session)
        tracking = service.track(reference)
        return service.analyze(tracking.logistics_id).model_dump(mode="json")


__all__ = ["analyze_logistics"]
