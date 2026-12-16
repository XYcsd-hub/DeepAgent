"""退款服务：refunds 表的资格判断、申请创建与审核。

严格使用 24 表字段：refund_no、order_id、payment_id、customer_id、
refund_amount、refund_reason、refund_status、processed_by、processed_at。

核心功能：
1. 退款查询：分页筛选退款单、按 ID 获取详情。
2. 资格判断：校验订单状态、重复申请、签收后 7 天期限与质量问题豁免。
3. 申请创建：校验权限与金额，创建待审核退款单并将订单置为退款中。
4. 退款审核：审批通过更新退款/订单状态，驳回时按支付物流记录恢复订单状态。

核心流程：
1. 退款查询（RefundService.list_refunds / get_refund）
分页与详情读取
按状态、客户、订单、登录用户与关键字过滤退款单，关键字同时匹配退款单号与订单号；按 ID 获取详情时不存在抛出 NotFoundError。

2. 资格判断（RefundService.check_eligibility）
评估退款资格
校验订单状态是否可退、是否已有进行中退款，以及签收/完成后 7 天期限；质量问题原因可豁免期限，最终输出 reasons 与建议退款金额。

3. 退款申请创建（RefundService.create_refund / _generate_refund_no）
新建待审核退款单
再次校验资格与客户归属，校验退款金额范围，关联最新支付记录并生成唯一 refund_no，创建 PENDING 退款单并将订单状态置为 REFUNDING。

4. 退款审核（RefundService.approve / reject）
处理退款结论
仅 PENDING 退款单可审批：通过时更新 refund_status/processed_by/processed_at 并将订单置为 REFUNDED；驳回时记为 REJECTED 并调用 _restore_order_status 按物流与支付记录恢复订单状态。
"""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timezone
from typing import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.constants import OrderStatus, RefundStatus
from app.core.exceptions import BusinessError, ConflictError, NotFoundError
from app.database.postgres.models import (
    Customer,
    Logistics,
    Order,
    Payment,
    Refund,
    User,
)
from app.database.postgres.repositories.base import BaseRepository
from app.schemas.refund import (
    RefundCreate,
    RefundEligibilityOut,
    RefundReviewRequest,
    RefundReviewResponse,
    RefundUpdate,
)

# 签收后可申请退款的天数
_REFUND_WINDOW_DAYS = 7

# 允许发起退款的订单状态
_REFUNDABLE_STATUSES = (
    OrderStatus.PAID,
    OrderStatus.SHIPPED,
    OrderStatus.DELIVERED,
    OrderStatus.COMPLETED,
)

# 已存在进行中的退款
_ACTIVE_REFUND_STATUSES = (
    RefundStatus.PENDING,
    RefundStatus.APPROVED,
    RefundStatus.PROCESSING,
)


# 退款数据访问仓库
class RefundRepository(BaseRepository[Refund]):
    """退款数据访问。"""

    model = Refund


# 退款业务服务
class RefundService:
    """退款业务逻辑。"""

    # 初始化退款服务，保存数据库会话与仓库
    def __init__(self, db: Session) -> None:
        """初始化退款服务。"""
        self.db = db
        self.repo = RefundRepository(db)

    # ------------------------------------------------------------------ 查询
    # 分页查询退款单列表
    def list_refunds(
        self,
        *,
        page: int = 1,
        page_size: int = 10,
        status: str | None = None,
        customer_id: int | None = None,
        order_id: int | None = None,
        user_id: int | None = None,
        keyword: str | None = None,
    ) -> tuple[Sequence[Refund], int]:
        """分页查询退款单。"""
        conditions = []
        stmt = select(Refund).join(Order, Order.id == Refund.order_id, isouter=True)
        count_stmt = (
            select(func.count(Refund.id))
            .select_from(Refund)
            .join(Order, Order.id == Refund.order_id, isouter=True)
        )

        if status:
            conditions.append(Refund.refund_status == status)
        if customer_id is not None:
            conditions.append(Refund.customer_id == customer_id)
        if order_id is not None:
            conditions.append(Refund.order_id == order_id)
        # 按登录用户过滤时需关联客户表
        if user_id is not None:
            stmt = stmt.join(Customer, Customer.id == Refund.customer_id)
            count_stmt = count_stmt.join(Customer, Customer.id == Refund.customer_id)
            conditions.append(Customer.account_user_id == user_id)
        # 关键字匹配退款单号或订单号
        if keyword:
            pattern = f"%{keyword.strip()}%"
            conditions.append(
                or_(Refund.refund_no.ilike(pattern), Order.order_no.ilike(pattern))
            )

        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)
        total = self.db.execute(count_stmt).scalar_one()
        stmt = (
            stmt.order_by(Refund.id.desc())
            .offset((max(page, 1) - 1) * page_size)
            .limit(page_size)
        )
        return self.db.execute(stmt).scalars().all(), total

    # 按 ID 获取退款单，不存在时抛出 404
    def get_refund(self, refund_id: int) -> Refund:
        """按 ID 获取退款单。"""
        return self.repo.get_or_404(refund_id, f"退款单不存在: {refund_id}")

    # ------------------------------------------------------------------ 资格判断
    # 判断订单是否满足退款条件
    def check_eligibility(
        self, order_id: int, reason: str | None = None
    ) -> RefundEligibilityOut:
        """按订单状态、签收时间与历史退款判断退款资格。

        ``reason`` 命中质量问题时，不受签收后 7 天无理由期限限制。
        """
        # 质量问题原因可突破 7 天期限
        quality_reason = bool(reason) and any(
            word in reason for word in ("质量", "破损", "损坏", "假货", "quality")
        )
        order = self.db.get(Order, order_id)
        if order is None:
            raise NotFoundError(f"订单不存在: {order_id}")

        reasons: list[str] = []
        eligible = True
        suggested_amount = 0.0
        max_refundable = round(
            float(order.payable_amount or order.total_amount or 0), 2
        )
        delivered_at: datetime | None = None
        days_since_delivery: int | None = None
        order_status_before = order.order_status

        # 按订单状态初步判断是否可退
        if order.order_status == OrderStatus.PENDING_PAYMENT:
            eligible = False
            reasons.append("订单尚未支付，无需退款")
        elif order.order_status == OrderStatus.CANCELLED:
            eligible = False
            reasons.append("订单已取消，无需退款")
        elif order.order_status == OrderStatus.REFUNDED:
            eligible = False
            reasons.append("订单已退款")
        elif order.order_status == OrderStatus.REFUNDING:
            eligible = False
            reasons.append("订单退款处理中，请勿重复申请")
        elif order.order_status not in _REFUNDABLE_STATUSES:
            eligible = False
            reasons.append(f"订单状态（{order.order_status}）不支持退款")
        else:
            reasons.append(f"订单状态（{order.order_status}）支持退款")
            suggested_amount = max_refundable

        # 检查是否已存在进行中的退款申请
        active_refund = self.db.execute(
            select(Refund)
            .where(
                Refund.order_id == order.id,
                Refund.refund_status.in_(_ACTIVE_REFUND_STATUSES),
            )
            .order_by(Refund.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if active_refund is not None:
            eligible = False
            reasons.append(
                f"已存在退款申请 {active_refund.refund_no}"
                f"（状态 {active_refund.refund_status}），请勿重复提交"
            )
            suggested_amount = 0.0

        # 已签收/已完成订单需校验签收后的 7 天期限
        if order.order_status in (OrderStatus.DELIVERED, OrderStatus.COMPLETED):
            logistics = self.db.execute(
                select(Logistics)
                .where(Logistics.order_id == order.id)
                .order_by(Logistics.id.desc())
                .limit(1)
            ).scalar_one_or_none()
            # 优先取物流签收时间，缺失时回退到订单更新时间
            delivered_at = (
                logistics.delivered_at
                if logistics and logistics.delivered_at
                else order.updated_at
            )
            if delivered_at is not None:
                if delivered_at.tzinfo is None:
                    delivered_at = delivered_at.replace(tzinfo=timezone.utc)
                days_since_delivery = max(
                    (datetime.now(timezone.utc) - delivered_at).days, 0
                )
                if days_since_delivery > _REFUND_WINDOW_DAYS:
                    # 超期时质量问题仍可退，否则拒绝
                    if quality_reason:
                        reasons.append(
                            f"已签收 {days_since_delivery} 天，质量问题不受 "
                            f"{_REFUND_WINDOW_DAYS} 天期限限制"
                        )
                    else:
                        eligible = False
                        suggested_amount = 0.0
                        reasons.append(
                            f"已签收 {days_since_delivery} 天，超过 "
                            f"{_REFUND_WINDOW_DAYS} 天退款期限"
                        )
                else:
                    reasons.append(
                        f"签收 {days_since_delivery} 天，在 "
                        f"{_REFUND_WINDOW_DAYS} 天退款期限内"
                    )

        return RefundEligibilityOut(
            order_id=order.id,
            order_no=order.order_no,
            order_status=order.order_status,
            eligible=eligible,
            reasons=reasons,
            suggested_amount=round(suggested_amount, 2),
            max_refundable_amount=max_refundable,
            delivered_at=delivered_at,
            days_since_delivery=days_since_delivery,
            policy={
                "window_days": _REFUND_WINDOW_DAYS,
                "refundable_statuses": list(_REFUNDABLE_STATUSES),
                "full_refund_before_shipping": True,
                "description": "支持未支付取消，已支付订单在签收后 7 天内可申请退款",
            },
            order_status_before=order_status_before,
        )

    # ------------------------------------------------------------------ 创建
    # 创建退款申请
    def create_refund(self, payload: RefundCreate, actor: User | None = None) -> Refund:
        """创建退款申请：先校验资格，通过后锁定订单为退款中。

        customer 角色只能对本人订单发起退款。
        """
        eligibility = self.check_eligibility(payload.order_id, reason=payload.reason)
        if not eligibility.eligible:
            raise BusinessError("不满足退款条件：" + "；".join(eligibility.reasons))

        order = self.db.get(Order, payload.order_id)
        if order is None:  # pragma: no cover - check_eligibility 已校验
            raise NotFoundError(f"订单不存在: {payload.order_id}")

        # 普通客户只能对本人订单申请退款
        if actor is not None:
            from app.dependencies import user_roles
            from app.core.constants import Roles

            roles = set(user_roles(actor))
            if Roles.CUSTOMER in roles and not (roles & set(Roles.STAFF)):
                from app.services.customer_service import CustomerService

                own_id = CustomerService(self.db).get_customer_id_for_user(actor)
                if own_id is None:
                    raise BusinessError("账号未绑定客户资料，无法申请退款")
                if order.customer_id != own_id:
                    raise BusinessError("只能对本人订单申请退款")

        # 未指定金额时使用系统建议金额，并校验金额范围
        amount = payload.amount
        amount = (
            round(float(amount), 2)
            if amount is not None
            else eligibility.suggested_amount
        )
        if amount <= 0:
            raise BusinessError("退款金额必须大于 0")
        if amount > eligibility.max_refundable_amount + 0.001:
            raise BusinessError(
                f"退款金额不能超过可退金额 {eligibility.max_refundable_amount:.2f}"
            )

        # 再次确认不存在进行中的退款申请
        exists = self.db.execute(
            select(Refund.id)
            .where(
                Refund.order_id == order.id,
                Refund.refund_status.in_(_ACTIVE_REFUND_STATUSES),
            )
            .limit(1)
        ).scalar_one_or_none()
        if exists is not None:
            raise ConflictError("该订单已存在进行中的退款申请")

        # 关联订单最新一条支付记录
        payment = self.db.execute(
            select(Payment)
            .where(Payment.order_id == order.id)
            .order_by(Payment.id.desc())
            .limit(1)
        ).scalar_one_or_none()

        reason = payload.reason.strip()
        # 补充说明拼接到退款原因后
        if payload.description:
            reason = f"{reason} | {payload.description.strip()}"

        refund = Refund(
            refund_no=self._generate_refund_no(),
            order_id=order.id,
            payment_id=payment.id if payment is not None else None,
            customer_id=order.customer_id,
            refund_amount=amount,
            refund_reason=reason,
            refund_status=RefundStatus.PENDING,
        )
        self.db.add(refund)
        # 锁定订单状态为退款中，防止重复申请
        order.order_status = OrderStatus.REFUNDING
        self.db.commit()
        self.db.refresh(refund)
        return refund

    # 更新退款申请（管理端）
    def update_refund(self, refund_id: int, payload: RefundUpdate) -> Refund:
        """更新退款申请（管理端）。"""
        refund = self.get_refund(refund_id)
        for key, value in payload.model_dump(exclude_unset=True).items():
            if hasattr(refund, key):
                setattr(refund, key, value)
        self.db.commit()
        self.db.refresh(refund)
        return refund

    # ------------------------------------------------------------------ 审核
    # 审批通过退款
    def approve(
        self, refund_id: int, reviewer_id: int, payload: RefundReviewRequest | None = None
    ) -> RefundReviewResponse:
        """审批通过退款：更新退款单与订单状态。"""
        refund = self.get_refund(refund_id)
        # 仅待审核状态的退款单可审批
        if refund.refund_status != RefundStatus.PENDING:
            raise ConflictError(f"当前退款状态（{refund.refund_status}）不可审批")

        order = self.db.get(Order, refund.order_id)
        if order is None:
            raise NotFoundError(f"订单不存在: {refund.order_id}")

        request = payload or RefundReviewRequest()
        # 审核可下调核准金额，但不能超过申请金额
        if request.amount is not None:
            if request.amount > float(refund.refund_amount):
                raise BusinessError("核准金额不能超过申请金额")
            refund.refund_amount = round(float(request.amount), 2)

        refund.refund_status = RefundStatus.APPROVED
        refund.processed_by = reviewer_id
        refund.processed_at = datetime.now(timezone.utc)
        if request.remark:
            refund.refund_reason = f"{refund.refund_reason or ''} | 审核意见：{request.remark}".strip()
        # 退款通过后同步更新订单状态
        order.order_status = OrderStatus.REFUNDED
        order.payment_status = "refunded"
        self.db.commit()
        self.db.refresh(refund)
        return RefundReviewResponse(
            refund_id=refund.id,
            refund_no=refund.refund_no,
            refund_status=refund.refund_status,
            order_id=refund.order_id,
            order_status=order.order_status,
            message="退款已通过",
        )

    # 驳回退款申请
    def reject(
        self, refund_id: int, reviewer_id: int, payload: RefundReviewRequest | None = None
    ) -> RefundReviewResponse:
        """驳回退款：恢复订单原状态。"""
        refund = self.get_refund(refund_id)
        # 仅待审核状态的退款单可审批
        if refund.refund_status != RefundStatus.PENDING:
            raise ConflictError(f"当前退款状态（{refund.refund_status}）不可审批")

        order = self.db.get(Order, refund.order_id)
        if order is None:
            raise NotFoundError(f"订单不存在: {refund.order_id}")

        request = payload or RefundReviewRequest()
        refund.refund_status = RefundStatus.REJECTED
        refund.processed_by = reviewer_id
        refund.processed_at = datetime.now(timezone.utc)
        if request.remark:
            refund.refund_reason = f"{refund.refund_reason or ''} | 审核意见：{request.remark}".strip()

        # 订单处于退款中时恢复为退款前的状态
        if order.order_status == OrderStatus.REFUNDING:
            order.order_status = self._restore_order_status(order)

        self.db.commit()
        self.db.refresh(refund)
        return RefundReviewResponse(
            refund_id=refund.id,
            refund_no=refund.refund_no,
            refund_status=refund.refund_status,
            order_id=refund.order_id,
            order_status=order.order_status,
            message="退款已驳回",
        )

    # ------------------------------------------------------------------ 内部
    # 根据物流与支付记录推断订单应恢复的状态
    def _restore_order_status(self, order: Order) -> str:
        """退款驳回后，根据支付/物流记录恢复订单状态。"""
        logistics = self.db.execute(
            select(Logistics)
            .where(Logistics.order_id == order.id)
            .order_by(Logistics.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        # 已签收优先，其次已发货
        if logistics is not None and logistics.delivered_at is not None:
            return OrderStatus.DELIVERED
        if logistics is not None and logistics.shipped_at is not None:
            return OrderStatus.SHIPPED
        # 无物流记录时根据支付记录判断是否已付款
        payment = self.db.execute(
            select(Payment)
            .where(Payment.order_id == order.id)
            .order_by(Payment.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if payment is not None and payment.payment_status == "paid":
            return OrderStatus.PAID
        if float(order.paid_amount or 0) > 0:
            return OrderStatus.PAID
        return OrderStatus.PENDING_PAYMENT

    # 生成唯一退款单号
    def _generate_refund_no(self) -> str:
        """生成退款单号：RF + 时间戳 + 随机后缀。"""
        now = datetime.now(timezone.utc)
        # 最多重试 5 次，冲突时回退到 uuid 后缀
        for _ in range(5):
            candidate = f"RF{now:%Y%m%d%H%M%S}{random.randint(0, 999):03d}"
            if self.repo.get_by(refund_no=candidate) is None:
                return candidate
        return f"RF{now:%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}"
