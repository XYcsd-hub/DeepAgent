"""工具：创建退款申请（写操作，高风险，需权限 refund:create）。

数据库路径使用 refunds 规范字段；数据库不可用时写入演示数据。
创建前会校验订单是否存在、是否已有处理中的退款、是否符合退款资格，
通过后生成退款单并把订单状态更新为退款中。输入订单号、退款原因及可选金额与
补充说明；输出退款单号、退款金额、资格判断与预计到账时间。

核心流程：
1. 参数校验（create_refund）
生成退款单号并校验入参
由 @tool 校验 order_no、reason 必填与 refund:create 权限，并生成 RF+日期+随机码的 refund_no。

2. 数据库访问（session_scope / Order / Refund / Payment）
查询订单与重复退款
按订单号查询订单、检查是否存在 pending/approved/processing 状态退款，并查询物流签收时间与最近支付记录。

3. 资格校验（_evaluate_order）
确认退款资格
调用 _evaluate_order 校验订单状态与签收时限，不符合条件时返回 created=False 及资格说明。

4. 创建退款（Refund / Order）
写入退款单并同步状态
新建 pending 状态 Refund 记录，将订单状态更新为 refunding，并附加预计到账时间返回。

5. 演示数据回退（demo_data.REFUNDS / ORDERS）
降级写入内存数据
数据库不可用或未找到时在演示数据中完成去重、资格校验、追加退款记录并同步订单状态。

6. 标准结果返回（create_refund）
输出退款单信息
返回 created、refund_no、订单号、退款金额、eligibility、eta 与 source 等统一字段。
"""

from __future__ import annotations

import logging
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Logistics, Order, Payment, Refund
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data
from app.tools.refund.check_refund_eligibility import _evaluate_order

logger = logging.getLogger(__name__)

# 进行中的退款状态（用于防止重复申请）
_ACTIVE_STATUSES = ("pending", "approved", "processing")


# 创建退款申请工具
@tool(
    name="create_refund",
    description=(
        "为客户创建退款申请（需先确认订单与退款资格）。属于写操作，需要 refund:create 权限。"
        "会自动校验资格、防重复申请，并返回退款单号与预计到账时间。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "order_no": {"type": "string", "description": "订单号（必填）"},
            "reason": {"type": "string", "description": "退款原因（必填），例如 质量问题 / 不想要了"},
            "amount": {"type": "number", "description": "退款金额，缺省为订单实付金额"},
            "description": {"type": "string", "description": "补充说明，例如商品问题描述"},
        },
        "required": ["order_no", "reason"],
        "additionalProperties": False,
    },
    permission="refund:create",
    risk_level="high",
    tags=["refund", "write"],
)
def create_refund(
    order_no: str,
    reason: str,
    amount: float | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """创建退款申请，返回退款单信息。

    参数：
        order_no：订单号（必填）。
        reason：退款原因（必填，例如 质量问题 / 不想要了）。
        amount：退款金额（可选，缺省为订单实付金额）。
        description：补充说明（可选，例如商品问题描述）。
    返回退款单号、退款金额、资格判断与预计到账时间。
    """
    # 生成退款单号（RF + 日期 + 4 位随机码）
    refund_no = f"RF{demo_data.now().strftime('%Y%m%d')}{uuid.uuid4().hex[:4].upper()}"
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
            # 检查该订单是否已有处理中的退款申请，防止重复提交
            existing = (
                session.execute(
                    select(Refund).where(
                        Refund.order_id == order.id,
                        Refund.refund_status.in_(_ACTIVE_STATUSES),
                    )
                )
                .scalars()
                .first()
            )
            if existing is not None:
                return {
                    "created": False,
                    "order_no": order.order_no,
                    "refund_no": existing.refund_no,
                    "message": "该订单已有处理中的退款申请，请勿重复提交。",
                    "existing_refund": demo_data.refund_to_dict(existing),
                    "source": "database",
                }
            # 查询物流记录以获取签收时间
            logistics = (
                session.execute(
                    select(Logistics).where(Logistics.order_id == order.id)
                )
                .scalars()
                .first()
            )
            # 校验订单是否符合退款资格
            eligibility = _evaluate_order(
                order_no=order.order_no,
                status=order.order_status,
                payable_amount=demo_data.money(order.payable_amount),
                delivered_at=getattr(logistics, "delivered_at", None),
                reason=reason,
                amount=amount,
            )
            if not eligibility["eligible"]:
                return {
                    "created": False,
                    "order_no": order.order_no,
                    "message": "订单不符合退款条件，未创建退款申请。",
                    "eligibility": eligibility,
                    "source": "database",
                }
            # 查询最近一条支付记录，用于关联退款单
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
            # 拼接退款原因与补充说明
            refund_reason = reason.strip()
            if description:
                refund_reason = f"{refund_reason} | {description.strip()}"
            # 新建待审核的退款记录
            refund = Refund(
                refund_no=refund_no,
                order_id=order.id,
                payment_id=payment.id if payment is not None else None,
                customer_id=order.customer_id,
                refund_amount=Decimal(str(eligibility["suggested_amount"])),
                refund_reason=refund_reason,
                refund_status="pending",
            )
            session.add(refund)
            # 订单状态同步更新为退款中
            order.order_status = "refunding"
            session.flush()
            data = demo_data.refund_to_dict(refund)
            data.update(
                {
                    "created": True,
                    "order_no": order.order_no,
                    "eligibility": eligibility,
                    "eta": "审核通过后 1-3 个工作日原路退回",
                    "source": "database",
                }
            )
            return data
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, LookupError):
            logger.warning("create_refund 数据库操作失败，回退演示数据: %s", exc)

    # 数据库不可用或未找到时回退演示数据
    order = demo_data.find_order(order_no=order_no)
    if order is None:
        return {
            "created": False,
            "order_no": order_no,
            "message": "未找到该订单，无法创建退款申请。",
            "source": "demo",
        }
    # 演示数据中同样检查是否已有处理中的退款
    existing = next(
        (
            item
            for item in demo_data.REFUNDS
            if item["order_no"] == order["order_no"]
            and item.get("status") in _ACTIVE_STATUSES
        ),
        None,
    )
    if existing is not None:
        return {
            "created": False,
            "order_no": order["order_no"],
            "refund_no": existing["refund_no"],
            "message": "该订单已有处理中的退款申请，请勿重复提交。",
            "existing_refund": demo_data.refund_to_dict(demo_data.as_object(existing)),
            "source": "demo",
        }
    # 从演示物流数据中查找对应订单的签收时间
    logistics = next(
        (item for item in demo_data.LOGISTICS if item["order_no"] == order["order_no"]),
        None,
    )
    eligibility = _evaluate_order(
        order_no=order["order_no"],
        status=order["status"],
        payable_amount=demo_data.money(order["payable_amount"]),
        delivered_at=logistics.get("delivered_at") if logistics else None,
        reason=reason,
        amount=amount,
    )
    if not eligibility["eligible"]:
        return {
            "created": False,
            "order_no": order["order_no"],
            "message": "订单不符合退款条件，未创建退款申请。",
            "eligibility": eligibility,
            "source": "demo",
        }
    # 构造演示退款记录并追加到内存列表
    record = {
        "id": len(demo_data.REFUNDS) + 1,
        "refund_no": refund_no,
        "order_no": order["order_no"],
        "order_id": order["id"],
        "customer_id": order["customer_id"],
        "amount": eligibility["suggested_amount"],
        "reason": reason,
        "description": description,
        "status": "pending",
        "created_at": demo_data.iso(demo_data.now()),
    }
    demo_data.REFUNDS.append(record)
    # 同步把演示订单状态改为退款中
    for stored in demo_data.ORDERS:
        if stored["order_no"] == order["order_no"]:
            stored["status"] = "refunding"
            break
    data = demo_data.refund_to_dict(demo_data.as_object(record))
    data.update(
        {
            "created": True,
            "order_no": order["order_no"],
            "eligibility": eligibility,
            "eta": "审核通过后 1-3 个工作日原路退回",
            "source": "demo",
        }
    )
    return data
