"""工具：修改客户资料（写操作，高风险，需权限 customer:write）。

仅允许修改 customers 表中的 customer_name、phone、email、remark。
tags 等旧字段没有对应列，已移除。

核心流程：
1. 参数与权限校验（@tool / update_customer_info）
收集待更新字段
装饰器声明 customer_id 为必填，并设置 customer:write 权限与高风险。
仅收集非空的 customer_name、phone、email、remark，全部为空时返回 updated=False 提示。

2. 数据库更新（session_scope / update_customer_info）
写入 customers 表
按客户ID读取 Customer 记录，保存更新前快照后逐字段 setattr 并 flush。
返回变更前后字典、changed_fields 与 source 为 database。

3. 演示数据回退（demo_data.find_customer / demo_data.CUSTOMERS）
数据库异常时降级
数据库异常或客户不存在时通过 demo_data.find_customer 查找演示客户。
在 demo_data.CUSTOMERS 中定位记录并更新字段，修改仅在本次进程内生效。

4. 返回标准结果（demo_data.customer_to_dict / update_customer_info）
输出变更对比
将变更前后对象序列化为规范字段字典。
返回 updated、customer_id、before、after、changed_fields 与 source。
"""

from __future__ import annotations

import logging
from typing import Any

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Customer
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)


# 修改客户资料工具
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
    """更新客户资料，返回变更前后的关键字段。

    参数：
        customer_id：客户ID（必填）。
        customer_name / phone / email / remark：需要修改的字段（可选，至少一个）。
    返回是否更新成功、变更前后内容与变更字段列表。
    """
    # 收集非空更新字段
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
        # 优先更新数据库并返回变更前后对比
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

    # 数据库不可用时回退演示数据，修改仅进程内生效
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
    # 在演示数据列表中定位并更新对应客户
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
