"""工具：取消订单（写操作，高风险，需权限 order:write）。

仅未发货订单可直接取消；已发货订单引导拒收或走退货退款流程。
优先在数据库更新 orders 表订单状态并生成退款安排，数据库不可用或查不到时
回退 demo_data 演示数据（修改仅在本次进程内生效）。
输入订单号与可选取消原因；输出取消结果、状态变化与退款计划。

核心流程：
1. 参数与权限校验（@tool / cancel_order）
校验取消入参
装饰器声明 order_no 为必填并设置 order:write 权限与高风险。
参数校验层负责拦截缺少订单号的调用。

2. 数据库查询与状态校验（session_scope / cancel_order）
读取订单并判断可取消性
按订单号查询 orders 记录，不在 _CANCELLABLE_STATUS（pending_payment / paid）时返回不可取消提示。
校验通过后将订单状态更新为 cancelled 并把取消原因追加到备注。

3. 退款安排与演示数据回退（Payment / demo_data.find_order / demo_data.ORDERS）
确定退款渠道并兜底
数据库路径查询最近一条 Payment 记录确定退款渠道，组装退款金额、渠道与到账时效。
数据库异常或未找到时在 demo_data.ORDERS 中更新状态与备注，修改仅在进程内生效。

4. 返回标准结果（cancel_order）
输出取消结果字典
返回 cancelled、order_no、previous_status、current_status、reason、refund_plan 与 source。
失败场景返回 cancelled=False 及对应提示信息。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Order, Payment
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)

# 允许取消的订单状态（仅未发货订单）
_CANCELLABLE_STATUS = {"pending_payment", "paid"}


# 取消订单工具
@tool(
    name="cancel_order",
    description=(
        "取消未发货订单并说明退款安排。属于写操作，需要 order:write 权限。"
        "已发货订单不能直接取消，需引导客户拒收或申请退货退款。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "order_no": {"type": "string", "description": "订单号（必填）"},
            "reason": {"type": "string", "description": "取消原因，例如 不想要了 / 地址填错"},
        },
        "required": ["order_no"],
        "additionalProperties": False,
    },
    permission="order:write",
    risk_level="high",
    tags=["order", "write", "cancel"],
)
def cancel_order(order_no: str, reason: str | None = None) -> dict[str, Any]:
    """取消订单，返回取消结果与退款提示。

    参数：
        order_no：订单号（必填）。
        reason：取消原因（可选，例如 不想要了 / 地址填错）。
    返回是否取消成功、订单状态变化与退款计划。
    """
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
            # 只有未发货状态的订单才允许取消
            if order.order_status not in _CANCELLABLE_STATUS:
                return {
                    "cancelled": False,
                    "order_no": order.order_no,
                    "order_status": order.order_status,
                    "message": "订单已发货，无法直接取消。可拒收包裹，或签收后申请退货退款。",
                    "source": "database",
                }
            # 记录取消前状态并更新为已取消，同时追加取消原因到备注
            previous_status = order.order_status
            order.order_status = "cancelled"
            if reason:
                order.remark = f"{order.remark or ''} 取消原因：{reason}".strip()
            # 查询最近一条支付记录，用于确定退款渠道
            payment = (
                session.execute(
                    select(Payment)
                    .where(Payment.order_id == order.id)
                    .order_by(Payment.id.desc())
                    .limit(1)
                )
                .scalars()
                .first()
            )
            session.flush()
            # 返回取消结果及退款安排
            return {
                "cancelled": True,
                "order_no": order.order_no,
                "previous_status": previous_status,
                "current_status": order.order_status,
                "reason": reason,
                "refund_plan": {
                    "amount": demo_data.money(order.payable_amount),
                    "channel": (
                        payment.payment_method if payment is not None else None
                    )
                    or "原支付渠道",
                    "eta": "1-3 个工作日原路退回",
                },
                "source": "database",
            }
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("cancel_order 数据库操作失败，回退演示数据: %s", exc)

    # 数据库不可用或未找到时回退演示数据
    order = demo_data.find_order(order_no=order_no)
    if order is None:
        return {
            "cancelled": False,
            "order_no": order_no,
            "message": "未找到该订单。",
            "source": "demo",
        }
    # 演示数据同样只允许未发货订单取消
    if order["status"] not in _CANCELLABLE_STATUS:
        return {
            "cancelled": False,
            "order_no": order["order_no"],
            "order_status": order["status"],
            "message": "订单已发货，无法直接取消。可拒收包裹，或签收后申请退货退款。",
            "source": "demo",
        }
    previous_status = order["status"]
    # 在演示数据列表中更新对应订单的状态与备注
    for stored in demo_data.ORDERS:
        if stored["order_no"] == order["order_no"]:
            stored["status"] = "cancelled"
            if reason:
                stored["remark"] = f"{stored.get('remark') or ''} 取消原因：{reason}".strip()
            break
    return {
        "cancelled": True,
        "order_no": order["order_no"],
        "previous_status": previous_status,
        "current_status": "cancelled",
        "reason": reason,
        "refund_plan": {
            "amount": demo_data.money(order["payable_amount"]),
            "channel": order.get("payment_method") or "原支付渠道",
            "eta": "1-3 个工作日原路退回",
        },
        "source": "demo",
        "note": "当前为演示数据模式，修改仅在本次进程内生效。",
    }
