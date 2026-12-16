"""工具：检查退款资格（只读，需权限 refund:read）。

根据订单状态、签收时间与售后政策判断是否可退款，给出建议金额与办理路径。
优先查询数据库 orders + logistics 表，数据库不可用或查不到时回退 ``demo_data``
演示数据。支持订单号或客户ID（查最近订单）；输入可选退款原因与期望金额，
输出是否可退、原因说明、建议退款金额与下一步操作。

核心流程：
1. 参数校验（check_refund_eligibility）
确认查询条件
校验 order_no 与 customer_id 至少提供一个，否则返回 eligible=False 及提示信息。

2. 数据库查询（session_scope / Order / Logistics）
读取订单与签收时间
由 ToolManager 校验 refund:read 权限后，按客户范围与订单号查询订单及物流记录，获取订单状态、实付金额与签收时间。

3. 资格评估（_evaluate_order）
判断是否可退
结合订单状态、7 天无理由退货期、质量问题例外与期望金额计算 eligible、reasons、suggested_amount 及 next_steps。

4. 演示数据回退（demo_data.find_order / LOGISTICS）
降级判断
数据库不可用或未找到订单时从 demo_data 匹配订单与签收时间，并复用 _evaluate_order 计算资格。

5. 标准结果返回（check_refund_eligibility）
输出判断结果
返回包含 eligible、reasons、suggested_amount、order_status、days_since_delivery、policy 与 source 的字典。
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Logistics, Order
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)

# 签收后支持无理由退货的天数
RETURN_WINDOW_DAYS = 7


# 检查退款资格工具
@tool(
    name="check_refund_eligibility",
    description=(
        "检查订单退款资格：是否在 7 天无理由退货期内、可退金额、不可退原因与办理建议。"
        "支持订单号或客户ID（查最近订单）；用于退款咨询、退货判断。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "order_no": {"type": "string", "description": "订单号"},
            "customer_id": {"type": "integer", "description": "客户ID，未提供订单号时使用"},
            "reason": {"type": "string", "description": "退款原因，例如 质量问题 / 不想要了 / 物流破损"},
            "amount": {"type": "number", "description": "期望退款金额，缺省按实付金额判断"},
        },
        "additionalProperties": False,
    },
    permission="refund:read",
    risk_level="low",
    tags=["refund", "read", "eligibility"],
)
def check_refund_eligibility(
    order_no: str | None = None,
    customer_id: int | None = None,
    reason: str | None = None,
    amount: float | None = None,
) -> dict[str, Any]:
    """判断退款资格，返回 eligible / reasons / suggested_amount。

    参数：
        order_no：订单号（可选，与客户ID至少提供一个）。
        customer_id：客户ID（可选，未提供订单号时查询最近订单）。
        reason：退款原因（可选，例如 质量问题 / 不想要了 / 物流破损）。
        amount：期望退款金额（可选，缺省按实付金额判断）。
    返回是否可退、原因说明、建议金额与下一步操作。
    """
    # 订单号与客户ID至少提供一个，否则直接提示
    if not order_no and customer_id is None:
        return {
            "eligible": False,
            "message": "请提供订单号或客户ID，我帮您判断退款资格。",
            "source": "demo",
        }

    try:
        # 优先通过数据库查询订单与物流签收时间
        with session_scope() as session:
            stmt = select(Order)
            if customer_id is not None:
                stmt = stmt.where(Order.customer_id == int(customer_id))
            if order_no:
                stmt = stmt.where(Order.order_no == order_no.strip())
            order = session.execute(stmt.order_by(Order.id.desc())).scalars().first()
            if order is None:
                raise LookupError("订单不存在")
            # 查询订单对应的物流记录，用于获取签收时间
            logistics = (
                session.execute(
                    select(Logistics).where(Logistics.order_id == order.id)
                )
                .scalars()
                .first()
            )
            # 调用统一判断逻辑评估退款资格
            result = _evaluate_order(
                order_no=order.order_no,
                status=order.order_status,
                payable_amount=demo_data.money(order.payable_amount),
                delivered_at=getattr(logistics, "delivered_at", None),
                reason=reason,
                amount=amount,
            )
            result["source"] = "database"
            return result
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("check_refund_eligibility 查询数据库失败，回退演示数据: %s", exc)

    # 数据库不可用或未找到时回退演示数据
    order = demo_data.find_order(order_no=order_no, customer_id=customer_id)
    if order is None:
        return {
            "eligible": False,
            "message": "未找到对应的订单，无法判断退款资格。",
            "source": "demo",
        }
    # 从演示物流数据中查找对应订单的签收时间
    logistics = next(
        (item for item in demo_data.LOGISTICS if item["order_no"] == order["order_no"]),
        None,
    )
    delivered_at = logistics.get("delivered_at") if logistics else None
    result = _evaluate_order(
        order_no=order["order_no"],
        status=order["status"],
        payable_amount=demo_data.money(order["payable_amount"]),
        delivered_at=delivered_at,
        reason=reason,
        amount=amount,
    )
    result["source"] = "demo"
    return result


# 退款资格核心判断：综合订单状态、签收天数与退款原因
def _evaluate_order(
    *,
    order_no: str,
    status: str,
    payable_amount: float,
    delivered_at: Any,
    reason: str | None,
    amount: float | None,
) -> dict[str, Any]:
    """退款资格核心判断逻辑（数据库与演示数据共用）。

    参数：
        order_no：订单号。
        status：订单状态。
        payable_amount：订单实付金额。
        delivered_at：签收时间（可能为空）。
        reason：退款原因（可选）。
        amount：期望退款金额（可选）。
    返回包含是否可退、原因列表、建议金额与下一步操作的字典。
    """
    reasons: list[str] = []
    days_since_delivery: int | None = None
    # 计算距签收已过去的天数，时间解析失败时视为未知
    if delivered_at:
        try:
            delivered_dt = (
                delivered_at
                if isinstance(delivered_at, datetime)
                else datetime.fromisoformat(str(delivered_at))
            )
            if delivered_dt.tzinfo is None:
                delivered_dt = delivered_dt.replace(tzinfo=timezone.utc)
            days_since_delivery = (demo_data.now() - delivered_dt).days
        except (TypeError, ValueError):
            days_since_delivery = None

    # 按订单状态判断是否可退款
    eligible = False
    if status == "pending_payment":
        reasons.append("订单尚未支付，无需退款，可直接取消订单")
    elif status in {"paid", "shipped"}:
        eligible = True
        reasons.append("订单未签收，可取消订单或拒收后全额退款")
    elif status == "delivered":
        # 已签收：按 7 天无理由政策判断，缺少签收时间时从宽受理
        if days_since_delivery is None:
            eligible = True
            reasons.append("订单已签收，未查询到签收时间，按 7 天无理由政策受理")
        elif days_since_delivery <= RETURN_WINDOW_DAYS:
            eligible = True
            reasons.append(f"签收 {days_since_delivery} 天，处于 7 天无理由退货期内")
        else:
            reasons.append(
                f"签收已 {days_since_delivery} 天，超出 7 天无理由退货期，仅质量问题可申请"
            )
    elif status in {"completed"}:
        if days_since_delivery is not None and days_since_delivery <= RETURN_WINDOW_DAYS:
            eligible = True
            reasons.append("订单已完成但仍在 7 天无理由期内，可申请退货退款")
        else:
            reasons.append("订单已完成且超出退货时效，仅支持质量问题售后")
    elif status in {"cancelled"}:
        reasons.append("订单已取消，无需重复申请退款")
    elif status in {"refunding"}:
        eligible = True
        reasons.append("订单退款处理中，请耐心等待审核结果")
    elif status in {"refunded"}:
        reasons.append("订单已退款完成，无需重复申请")
    else:
        reasons.append(f"订单状态为 {status}，暂不支持退款")

    # 质量问题不受 7 天时限限制（已取消/已退款/退款中的订单除外）
    if reason and any(word in reason for word in ("质量", "破损", "损坏", "错发", "少件")):
        if status not in {"cancelled", "refunded", "refunding"}:
            eligible = True
            reasons.append("质量问题不受 7 天限制，可申请售后处理")

    # 建议退款金额不超过实付金额，不可退时为 0
    suggested = payable_amount if amount is None else min(float(amount), payable_amount)
    if not eligible:
        suggested = 0.0

    # 返回完整判断结果与后续操作建议
    return {
        "order_no": order_no,
        "eligible": eligible,
        "reasons": reasons,
        "suggested_amount": round(suggested, 2),
        "requested_amount": amount,
        "order_status": status,
        "days_since_delivery": days_since_delivery,
        "policy": f"签收后 {RETURN_WINDOW_DAYS} 天内支持无理由退货；质量问题不受时限限制。",
        "next_steps": (
            ["调用 create_refund 创建退款申请", "退款审核通过后 1-3 个工作日原路退回"]
            if eligible
            else ["向客户说明不符合退款条件的原因", "如商品存在质量问题，可申请售后检测或补偿"]
        ),
    }
