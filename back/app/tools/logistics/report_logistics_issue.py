"""工具：上报物流异常（写操作，高风险，需权限 logistics:write）。

使用 logistics.shipping_status 与 tracking_info（JSONB）登记异常。
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Logistics, Order
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)

_ISSUE_TYPES = {
    "delay": "物流延迟",
    "damaged": "包裹破损",
    "lost": "包裹丢失",
    "wrong_address": "地址异常",
    "rejected": "拒收退回",
    "other": "其他异常",
}

_SUGGESTIONS = {
    "delay": ["联系承运商催派并核实滞留原因", "向客户同步最新预计送达时间"],
    "damaged": ["引导客户拍照留证", "提供补发或全额退款方案"],
    "lost": ["承运商发起丢件核查", "核实后补发或全额退款"],
    "wrong_address": ["联系快递改派到正确地址", "确认新地址后同步客户"],
    "rejected": ["确认拒收原因", "包裹退回仓库后 1 个工作日内退款"],
    "other": ["记录异常详情并转人工核实"],
}


@tool(
    name="report_logistics_issue",
    description=(
        "上报物流异常（延迟/破损/丢件/错分/地址异常）并标记包裹异常状态。"
        "属于写操作，需要 logistics:write 权限；会返回异常单号与处理建议。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "tracking_no": {"type": "string", "description": "快递运单号"},
            "order_no": {"type": "string", "description": "订单号（二选一）"},
            "issue_type": {
                "type": "string",
                "enum": list(_ISSUE_TYPES.keys()),
                "description": "异常类型：delay 延迟 / damaged 破损 / lost 丢件 / wrong_address 地址异常 / rejected 拒收 / other",
            },
            "description": {"type": "string", "description": "异常描述，包含客户反馈与已核实信息"},
        },
        "required": ["issue_type"],
        "additionalProperties": False,
    },
    permission="logistics:write",
    risk_level="high",
    tags=["logistics", "write", "exception"],
)
def report_logistics_issue(
    issue_type: str = "other",
    tracking_no: str | None = None,
    order_no: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """上报物流异常，返回异常单号与处理建议。"""
    if not tracking_no and not order_no:
        return {
            "reported": False,
            "message": "请提供运单号或订单号后再上报物流异常。",
            "source": "demo",
        }
    issue_type = issue_type if issue_type in _ISSUE_TYPES else "other"
    issue_no = f"LG{demo_data.now().strftime('%Y%m%d')}{uuid.uuid4().hex[:6].upper()}"
    occurred_at = demo_data.now()
    event = {
        "time": demo_data.iso(occurred_at),
        "timestamp": demo_data.iso(occurred_at),
        "location": "客服系统",
        "status": "exception",
        "issue_type": issue_type,
        "description": f"客服上报物流异常：{_ISSUE_TYPES[issue_type]} {description or ''}".strip(),
    }

    try:
        with session_scope() as session:
            logistics = None
            if tracking_no:
                logistics = (
                    session.execute(
                        select(Logistics).where(
                            Logistics.logistics_no == tracking_no.strip()
                        )
                    )
                    .scalars()
                    .first()
                )
            if logistics is None and order_no:
                order = (
                    session.execute(
                        select(Order).where(Order.order_no == order_no.strip())
                    )
                    .scalars()
                    .first()
                )
                if order is not None:
                    logistics = (
                        session.execute(
                            select(Logistics).where(Logistics.order_id == order.id)
                        )
                        .scalars()
                        .first()
                    )
            if logistics is None:
                raise LookupError("物流记录不存在")
            info = dict(logistics.tracking_info or {})
            events = list(info.get("events") or [])
            events.append(event)
            info["events"] = events
            info["is_abnormal"] = True
            logistics.tracking_info = info
            logistics.shipping_status = (
                "exception" if issue_type == "lost" else "delayed"
            )
            session.flush()
            return {
                "reported": True,
                "issue_no": issue_no,
                "issue_type": issue_type,
                "issue_label": _ISSUE_TYPES[issue_type],
                "logistics_no": logistics.logistics_no,
                "shipping_status": logistics.shipping_status,
                "description": description,
                "suggestions": _SUGGESTIONS[issue_type],
                "next_action": "建议同步创建或更新工单，跟进承运商处理结果。",
                "source": "database",
            }
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("report_logistics_issue 数据库操作失败，回退演示数据: %s", exc)

    item = demo_data.find_logistics(tracking_no=tracking_no, order_no=order_no)
    if item is None:
        return {
            "reported": False,
            "message": "未找到对应的物流记录，无法上报异常。",
            "source": "demo",
        }
    for stored in demo_data.LOGISTICS:
        if stored["tracking_no"] == item["tracking_no"]:
            stored["is_abnormal"] = True
            stored["status"] = "exception" if issue_type == "lost" else "delayed"
            stored.setdefault("events", []).append(event)
            break
    return {
        "reported": True,
        "issue_no": issue_no,
        "issue_type": issue_type,
        "issue_label": _ISSUE_TYPES[issue_type],
        "logistics_no": item["tracking_no"],
        "order_no": item.get("order_no"),
        "shipping_status": "exception" if issue_type == "lost" else "delayed",
        "description": description,
        "suggestions": _SUGGESTIONS[issue_type],
        "next_action": "建议同步创建或更新工单，跟进承运商处理结果。",
        "source": "demo",
        "note": "当前为演示数据模式，修改仅在本次进程内生效。",
    }
