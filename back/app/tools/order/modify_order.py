"""工具：修改订单（写操作，高风险，需权限 order:write）。

24 表中 orders 只提供 shipping_address（字符串）与 remark 可修改字段；
receiver_name / receiver_phone 没有对应列，已移除。
优先在数据库更新未发货订单，数据库不可用或查不到时回退 ``demo_data``
演示数据（修改仅在本次进程内生效）。
输入订单号与新的收货地址/备注；输出修改前后的字段对比。

核心流程：
1. 参数收集与校验（modify_order）
确认待修改字段
收集 shipping_address、remark 中非空的更新字段，至少提供一个可修改字段才继续，否则返回 modified=False 与提示。

2. 权限与数据库访问（tool 装饰器 / session_scope）
校验权限并查询订单
由 ToolManager 校验 order:write 权限与高风险审批，然后在数据库按订单号查询订单，不存在时抛出 LookupError 触发回退。

3. 业务逻辑（_EDITABLE_STATUS / Order）
校验状态并更新字段
仅允许 pending_payment、paid 状态订单修改，记录修改前后字段值并逐字段 setattr 写入后 session.flush() 持久化。

4. 演示数据回退（demo_data.find_order / ORDERS）
降级写入内存数据
数据库不可用或未找到时在演示订单列表中更新对应订单字段，同样限制仅未发货订单可修改。

5. 标准结果返回（modify_order）
输出修改对比
返回 modified、order_no、order_status、before、after、changed_fields 与 source 等标准字典字段。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Order
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)

# 允许修改的订单状态（仅未发货订单）
_EDITABLE_STATUS = {"pending_payment", "paid"}


# 修改订单工具
@tool(
    name="modify_order",
    description=(
        "修改未发货订单的收货地址或备注。"
        "属于写操作，需要 order:write 权限；已发货订单不能修改地址，需引导改派或拒收。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "order_no": {"type": "string", "description": "订单号（必填）"},
            "shipping_address": {
                "type": "string",
                "description": "新的收货地址（完整地址文本）",
            },
            "remark": {"type": "string", "description": "新的订单备注"},
        },
        "required": ["order_no"],
        "additionalProperties": False,
    },
    permission="order:write",
    risk_level="high",
    tags=["order", "write"],
)
def modify_order(
    order_no: str,
    shipping_address: str | None = None,
    remark: str | None = None,
) -> dict[str, Any]:
    """修改订单信息，返回修改前后的对比。

    参数：
        order_no：订单号（必填）。
        shipping_address：新的收货地址（可选，完整地址文本）。
        remark：新的订单备注（可选）。
    返回是否修改成功、修改前后字段对比与变更字段列表。
    """
    # 收集本次需要修改的字段
    updates: dict[str, Any] = {}
    if shipping_address is not None:
        updates["shipping_address"] = shipping_address
    if remark is not None:
        updates["remark"] = remark
    # 至少提供一个待修改字段，否则直接提示
    if not updates:
        return {
            "modified": False,
            "order_no": order_no,
            "message": "请提供需要修改的字段（shipping_address/remark）。",
        }

    try:
        # 优先走数据库路径
        with session_scope() as session:
            # 按订单号查询订单
            order = (
                session.execute(select(Order).where(Order.order_no == order_no.strip()))
                .scalars()
                .first()
            )
            if order is None:
                raise LookupError("订单不存在")
            # 只有未发货状态的订单才允许修改
            if order.order_status not in _EDITABLE_STATUS:
                return {
                    "modified": False,
                    "order_no": order.order_no,
                    "order_status": order.order_status,
                    "message": "订单已发货或已结束，无法直接修改。可联系快递改派，或拒收后重新下单。",
                    "source": "database",
                }
            # 记录修改前字段值
            before = {
                "shipping_address": order.shipping_address,
                "remark": order.remark,
            }
            # 逐字段写入新值并刷新到会话
            for field, value in updates.items():
                setattr(order, field, value)
            session.flush()
            # 记录修改后字段值
            after = {
                "shipping_address": order.shipping_address,
                "remark": order.remark,
            }
            return {
                "modified": True,
                "order_no": order.order_no,
                "order_status": order.order_status,
                "before": before,
                "after": after,
                "changed_fields": list(updates.keys()),
                "source": "database",
            }
    except Exception as exc:  # noqa: BLE001
        if isinstance(exc, LookupError):
            logger.info("modify_order 演示回退：%s", exc)
        else:
            logger.warning("modify_order 数据库操作失败，回退演示数据: %s", exc)

    # 数据库不可用或未找到时回退演示数据
    order = demo_data.find_order(order_no=order_no)
    if order is None:
        return {
            "modified": False,
            "order_no": order_no,
            "message": "未找到该订单。",
            "source": "demo",
        }
    # 演示数据同样只允许未发货订单修改
    if order["status"] not in _EDITABLE_STATUS:
        return {
            "modified": False,
            "order_no": order["order_no"],
            "order_status": order["status"],
            "message": "订单已发货或已结束，无法直接修改。可联系快递改派，或拒收后重新下单。",
            "source": "demo",
        }
    # 记录修改前字段值
    before = {
        "shipping_address": order.get("shipping_address"),
        "remark": order.get("remark"),
    }
    # 在演示数据列表中更新对应订单
    for stored in demo_data.ORDERS:
        if stored["order_no"] == order["order_no"]:
            stored.update(updates)
            break
    # 计算修改后字段值
    after = {
        "shipping_address": updates.get("shipping_address", before["shipping_address"]),
        "remark": updates.get("remark", before["remark"]),
    }
    return {
        "modified": True,
        "order_no": order["order_no"],
        "order_status": order["status"],
        "before": before,
        "after": after,
        "changed_fields": list(updates.keys()),
        "source": "demo",
        "note": "当前为演示数据模式，修改仅在本次进程内生效。",
    }
