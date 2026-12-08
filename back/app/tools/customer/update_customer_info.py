"""工具：修改客户资料（写操作，高风险，需权限 customer:write）。

仅允许修改 customers 表中的 customer_name、phone、email、remark。
tags 等旧字段没有对应列，已移除。
"""

from __future__ import annotations

import logging
from typing import Any

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Customer
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)


@tool(
    name="update_customer_info",
    description=(
        "修改客户资料（姓名、手机号、邮箱、备注）。"
        "属于写操作，需要 customer:write 权限；用于客户要求更新联系方式或备注信息。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "customer_id": {"type": "integer", "description": "客户ID（必填）"},
            "customer_name": {"type": "string", "description": "新的客户姓名"},
            "phone": {"type": "string", "description": "新的手机号"},
            "email": {"type": "string", "description": "新的邮箱"},
            "remark": {"type": "string", "description": "客服备注"},
        },
        "required": ["customer_id"],
        "additionalProperties": False,
    },
    permission="customer:write",
    risk_level="high",
    tags=["customer", "write"],
)
def update_customer_info(
    customer_id: int,
    customer_name: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    remark: str | None = None,
) -> dict[str, Any]:
    """更新客户资料，返回变更前后的关键字段。"""
    updates: dict[str, Any] = {}
    if customer_name is not None:
        updates["customer_name"] = customer_name
    if phone is not None:
        updates["phone"] = phone
    if email is not None:
        updates["email"] = email
    if remark is not None:
        updates["remark"] = remark
    if not updates:
        return {
            "updated": False,
            "message": "未提供需要修改的字段（customer_name/phone/email/remark）。",
            "customer_id": customer_id,
        }

    try:
        with session_scope() as session:
            customer = session.get(Customer, int(customer_id))
            if customer is None:
                raise LookupError("客户不存在")
            before = demo_data.customer_to_dict(customer)
            for field, value in updates.items():
                setattr(customer, field, value)
            session.flush()
            after = demo_data.customer_to_dict(customer)
            return {
                "updated": True,
                "customer_id": customer.id,
                "before": before,
                "after": after,
                "changed_fields": list(updates.keys()),
                "source": "database",
            }
    except Exception as exc:  # noqa: BLE001
        logger.warning("update_customer_info 更新数据库失败，回退演示数据: %s", exc)

    customer = demo_data.find_customer(customer_id=customer_id)
    if customer is None:
        return {
            "updated": False,
            "message": "未找到需要修改的客户。",
            "customer_id": customer_id,
            "source": "demo",
        }
    before = demo_data.customer_to_dict(customer)
    demo_updates: dict[str, Any] = {}
    if "customer_name" in updates:
        demo_updates["name"] = updates["customer_name"]
    for field in ("phone", "email", "remark"):
        if field in updates:
            demo_updates[field] = updates[field]
    for stored in demo_data.CUSTOMERS:
        if int(stored["id"]) == int(customer_id):
            stored.update(demo_updates)
            stored["last_contact_at"] = demo_data.now()
            customer = stored
            break
    after = demo_data.customer_to_dict(customer)
    return {
        "updated": True,
        "customer_id": int(customer_id),
        "before": before,
        "after": after,
        "changed_fields": list(updates.keys()),
        "source": "demo",
        "note": "当前为演示数据模式，修改仅在本次进程内生效。",
    }
