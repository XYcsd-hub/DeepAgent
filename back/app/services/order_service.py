"""订单服务：orders / order_items / payments 的查询、创建、修改与取消。

严格使用 24 表结构：
- 订单状态使用 orders.order_status；
- 商品明细写入 order_items；
- 支付记录写入 payments；
- 不使用 currency / receiver_name / receiver_phone / placed_at 等不存在的列。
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
    OrderItem,
    Payment,
    Refund,
)
from app.database.postgres.repositories.base import BaseRepository
from app.schemas.order import (
    OrderCancelRequest,
    OrderCancelResponse,
    OrderCreate,
    OrderItemCreate,
    OrderItemOut,
    OrderOut,
    OrderTimelineResponse,
    OrderUpdate,
    PaymentOut,
    TimelineNode,
)

# 取消订单允许的状态
_CANCELLABLE_STATUS = (OrderStatus.PENDING_PAYMENT, OrderStatus.PAID)

# 订单状态推进顺序（已完成订单不参与取消）
_STATUS_RANK = {
    OrderStatus.PENDING_PAYMENT: 0,
    OrderStatus.PAID: 1,
    OrderStatus.SHIPPED: 2,
    OrderStatus.DELIVERED: 3,
    OrderStatus.COMPLETED: 4,
}


class OrderRepository(BaseRepository[Order]):
    """订单数据访问。"""

    model = Order


class OrderService:
    """订单业务逻辑。"""

    def __init__(self, db: Session) -> None:
        """初始化订单服务。"""
        self.db = db
        self.repo = OrderRepository(db)

    # ------------------------------------------------------------------ 查询
    def list_orders(
        self,
        *,
        page: int = 1,
        page_size: int = 10,
        status: str | None = None,
        customer_id: int | None = None,
        user_id: int | None = None,
        keyword: str | None = None,
    ) -> tuple[Sequence[Order], int]:
        """分页查询订单，支持状态、客户、登录用户与关键字过滤。"""
        conditions = []
        need_customer_join = False

        stmt = select(Order)
        count_stmt = select(func.count(Order.id))

        if status:
            conditions.append(Order.order_status == status)
        if customer_id is not None:
            conditions.append(Order.customer_id == customer_id)

        if user_id is not None:
            stmt = stmt.join(Customer, Customer.id == Order.customer_id)
            count_stmt = count_stmt.join(Customer, Customer.id == Order.customer_id)
            conditions.append(Customer.account_user_id == user_id)
            need_customer_join = True

        if keyword:
            pattern = f"%{keyword.strip()}%"
            if not need_customer_join:
                stmt = stmt.join(
                    Customer, Customer.id == Order.customer_id, isouter=True
                )
                count_stmt = count_stmt.join(
                    Customer, Customer.id == Order.customer_id, isouter=True
                )
            conditions.append(
                or_(
                    Order.order_no.ilike(pattern),
                    Customer.phone.ilike(pattern),
                    Customer.customer_name.ilike(pattern),
                )
            )

        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)
        total = self.db.execute(count_stmt).scalar_one()
        stmt = (
            stmt.order_by(Order.id.desc())
            .offset((max(page, 1) - 1) * page_size)
            .limit(page_size)
        )
        return self.db.execute(stmt).scalars().all(), total

    def get_order(self, order_id: int) -> Order:
        """按 ID 获取订单。"""
        return self.repo.get_or_404(order_id, f"订单不存在: {order_id}")

    def get_order_by_no(self, order_no: str) -> Order | None:
        """按订单号查询订单。"""
        return self.repo.get_by(order_no=order_no.strip())

    def get_items(self, order_id: int) -> list[OrderItem]:
        return list(
            self.db.execute(
                select(OrderItem)
                .where(OrderItem.order_id == order_id)
                .order_by(OrderItem.id)
            )
            .scalars()
            .all()
        )

    def get_payments(self, order_id: int) -> list[Payment]:
        return list(
            self.db.execute(
                select(Payment)
                .where(Payment.order_id == order_id)
                .order_by(Payment.id)
            )
            .scalars()
            .all()
        )

    def to_out(self, order: Order) -> OrderOut:
        """ORM 订单 → 输出模型（附带商品明细与支付记录）。"""
        return self._build_out(
            order, self.get_items(order.id), self.get_payments(order.id)
        )

    def to_out_many(self, orders: Sequence[Order]) -> list[OrderOut]:
        """批量序列化订单，避免列表接口逐条查询 items/payments（N+1）。"""
        order_list = list(orders)
        if not order_list:
            return []
        ids = [order.id for order in order_list]
        items_by: dict[int, list[OrderItem]] = {}
        payments_by: dict[int, list[Payment]] = {}
        for item in (
            self.db.execute(
                select(OrderItem)
                .where(OrderItem.order_id.in_(ids))
                .order_by(OrderItem.id)
            )
            .scalars()
            .all()
        ):
            items_by.setdefault(item.order_id, []).append(item)
        for payment in (
            self.db.execute(
                select(Payment)
                .where(Payment.order_id.in_(ids))
                .order_by(Payment.id)
            )
            .scalars()
            .all()
        ):
            payments_by.setdefault(payment.order_id, []).append(payment)
        return [
            self._build_out(
                order, items_by.get(order.id, []), payments_by.get(order.id, [])
            )
            for order in order_list
        ]

    @staticmethod
    def _build_out(
        order: Order, items: list[OrderItem], payments: list[Payment]
    ) -> OrderOut:
        return OrderOut(
            id=order.id,
            order_no=order.order_no,
            customer_id=order.customer_id,
            total_amount=float(order.total_amount or 0),
            discount_amount=float(order.discount_amount or 0),
            payable_amount=float(order.payable_amount or 0),
            paid_amount=float(order.paid_amount or 0),
            order_status=order.order_status,
            payment_status=order.payment_status,
            shipping_address=order.shipping_address,
            remark=order.remark,
            created_at=order.created_at,
            updated_at=order.updated_at,
            items=[OrderItemOut.model_validate(item) for item in items],
            payments=[PaymentOut.model_validate(item) for item in payments],
        )

    # ------------------------------------------------------------------ 写入
    def create_order(self, payload: OrderCreate) -> Order:
        """创建订单，订单号为空时自动生成；商品写入 order_items。"""
        customer = self.db.get(Customer, payload.customer_id)
        if customer is None:
            raise NotFoundError(f"客户不存在: {payload.customer_id}")

        order_no = (payload.order_no or "").strip()
        if order_no:
            if self.repo.get_by(order_no=order_no) is not None:
                raise ConflictError("订单号已存在")
        else:
            order_no = self._generate_order_no()

        total = round(float(payload.total_amount), 2)
        discount = round(float(payload.discount_amount), 2)
        payable = (
            round(float(payload.payable_amount), 2)
            if payload.payable_amount is not None
            else round(max(total - discount, 0), 2)
        )

        order = Order(
            order_no=order_no,
            customer_id=customer.id,
            total_amount=total,
            discount_amount=discount,
            payable_amount=payable,
            paid_amount=round(float(payload.paid_amount), 2),
            order_status=payload.order_status,
            payment_status=payload.payment_status,
            shipping_address=payload.shipping_address,
            remark=payload.remark,
        )
        self.db.add(order)
        self.db.flush()
        self._replace_items(order.id, payload.items)
        if payload.payment is not None:
            self._create_payment(order, payload)
        self.db.commit()
        self.db.refresh(order)
        return order

    def update_order(self, order_id: int, payload: OrderUpdate) -> Order:
        """修改订单。取消订单请使用 cancel_order，避免绕过业务规则。"""
        order = self.get_order(order_id)
        data = payload.model_dump(exclude_unset=True)
        items = data.pop("items", None)

        if order.order_status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED):
            raise BusinessError("订单已取消或已退款，不可修改")
        if order.order_status in (
            OrderStatus.SHIPPED,
            OrderStatus.DELIVERED,
            OrderStatus.COMPLETED,
        ):
            changes = set(data) | ({"items"} if items is not None else set())
            if changes - {"remark"}:
                raise BusinessError("订单已发货或已完成，仅允许修改备注")

        if (
            data.get("order_status") == OrderStatus.CANCELLED
            and order.order_status != OrderStatus.CANCELLED
        ):
            raise BusinessError("请使用取消接口取消订单")

        raw_total = data.get("total_amount")
        raw_discount = data.get("discount_amount")
        total = float(raw_total if raw_total is not None else (order.total_amount or 0))
        discount = float(
            raw_discount if raw_discount is not None else (order.discount_amount or 0)
        )
        if "payable_amount" not in data and (
            "total_amount" in data or "discount_amount" in data
        ):
            data["payable_amount"] = round(max(total - discount, 0), 2)

        for field in (
            "total_amount",
            "discount_amount",
            "payable_amount",
            "paid_amount",
        ):
            if field in data and data[field] is not None:
                data[field] = round(float(data[field]), 2)

        for key, value in data.items():
            if hasattr(order, key):
                setattr(order, key, value)
        if items is not None:
            self._replace_items(
                order.id,
                [OrderItemCreate(**item) if isinstance(item, dict) else item for item in items],
            )
        self.db.commit()
        self.db.refresh(order)
        return order

    def cancel_order(
        self, order_id: int, payload: OrderCancelRequest | None = None
    ) -> OrderCancelResponse:
        """取消订单；仅待付款/已付款状态可取消。"""
        order = self.get_order(order_id)
        if order.order_status == OrderStatus.CANCELLED:
            raise ConflictError("订单已取消")
        if order.order_status not in _CANCELLABLE_STATUS:
            raise BusinessError(
                f"当前状态（{order.order_status}）不可取消，仅待付款/已付款订单可取消"
            )

        reason = (payload.reason or "").strip() if payload else ""
        refund_no: str | None = None
        paid_amount = float(order.paid_amount or 0)
        payable_amount = float(order.payable_amount or order.total_amount or 0)
        if paid_amount <= 0 and order.payment_status == "paid":
            paid_amount = payable_amount
        refund_amount = round(min(paid_amount, payable_amount), 2)
        if refund_amount > 0:
            from app.services.refund_service import RefundService

            refund = Refund(
                refund_no=RefundService(self.db)._generate_refund_no(),
                order_id=order.id,
                customer_id=order.customer_id,
                refund_amount=refund_amount,
                refund_reason=reason or "订单取消",
                refund_status=RefundStatus.PENDING,
            )
            self.db.add(refund)
            refund_no = refund.refund_no

        order.order_status = OrderStatus.CANCELLED
        if reason:
            prefix = f"{order.remark} | " if order.remark else ""
            order.remark = f"{prefix}取消原因: {reason}"
        self.db.commit()
        self.db.refresh(order)
        return OrderCancelResponse(
            order_id=order.id,
            order_no=order.order_no,
            order_status=order.order_status,
            refund_no=refund_no,
            message="订单已取消",
        )

    # ------------------------------------------------------------------ 时间线
    def get_timeline(self, order_id: int) -> OrderTimelineResponse:
        """构建订单状态节点时间线。"""
        order = self.get_order(order_id)
        payments = self.get_payments(order.id)
        payment = payments[-1] if payments else None
        logistics = self.db.execute(
            select(Logistics)
            .where(Logistics.order_id == order.id)
            .order_by(Logistics.id.desc())
            .limit(1)
        ).scalar_one_or_none()

        created_at = order.created_at
        status = order.order_status
        if status == OrderStatus.CANCELLED:
            nodes = [
                TimelineNode(
                    status=OrderStatus.PENDING_PAYMENT,
                    label="待付款",
                    timestamp=created_at,
                    description="订单已创建",
                    completed=True,
                ),
                TimelineNode(
                    status=OrderStatus.CANCELLED,
                    label="已取消",
                    timestamp=order.updated_at,
                    description="订单已取消",
                    completed=True,
                ),
            ]
            return OrderTimelineResponse(
                order_id=order.id,
                order_no=order.order_no,
                current_status=status,
                nodes=nodes,
            )

        rank = _STATUS_RANK.get(status, 0)
        if status in (OrderStatus.REFUNDING, OrderStatus.REFUNDED):
            rank = 1
        paid_at = payment.paid_at if payment else None
        shipped_at = logistics.shipped_at if logistics else None
        delivered_at = logistics.delivered_at if logistics else None

        nodes = [
            TimelineNode(
                status=OrderStatus.PENDING_PAYMENT,
                label="待付款",
                timestamp=created_at,
                description="订单已创建，等待付款",
                completed=True,
            ),
            TimelineNode(
                status=OrderStatus.PAID,
                label="已付款",
                timestamp=paid_at or (order.updated_at if rank >= 1 else None),
                description="订单已支付，等待发货",
                completed=rank >= 1,
            ),
            TimelineNode(
                status=OrderStatus.SHIPPED,
                label="已发货",
                timestamp=shipped_at if rank >= 2 else None,
                description="商品已交付承运商",
                completed=rank >= 2,
            ),
            TimelineNode(
                status=OrderStatus.DELIVERED,
                label="已签收",
                timestamp=delivered_at or (order.updated_at if rank >= 3 else None),
                description="商品已送达客户",
                completed=rank >= 3,
            ),
            TimelineNode(
                status=OrderStatus.COMPLETED,
                label="已完成",
                timestamp=order.updated_at if rank >= 4 else None,
                description="订单交易完成",
                completed=rank >= 4,
            ),
        ]
        if status == OrderStatus.REFUNDING:
            nodes.append(
                TimelineNode(
                    status=OrderStatus.REFUNDING,
                    label="退款中",
                    timestamp=order.updated_at,
                    description="订单退款处理中",
                    completed=True,
                )
            )
        elif status == OrderStatus.REFUNDED:
            nodes.append(
                TimelineNode(
                    status=OrderStatus.REFUNDED,
                    label="已退款",
                    timestamp=order.updated_at,
                    description="订单已退款",
                    completed=True,
                )
            )
        return OrderTimelineResponse(
            order_id=order.id,
            order_no=order.order_no,
            current_status=status,
            nodes=nodes,
        )

    # ------------------------------------------------------------------ 内部
    def _replace_items(self, order_id: int, items: list[OrderItemCreate]) -> None:
        self.db.execute(
            OrderItem.__table__.delete().where(OrderItem.order_id == order_id)
        )
        for item in items:
            subtotal = (
                round(float(item.subtotal), 2)
                if item.subtotal is not None
                else round(item.quantity * item.unit_price, 2)
            )
            self.db.add(
                OrderItem(
                    order_id=order_id,
                    product_name=item.product_name,
                    product_code=item.product_code,
                    quantity=item.quantity,
                    unit_price=round(float(item.unit_price), 2),
                    subtotal=subtotal,
                )
            )

    def _create_payment(self, order: Order, payload: OrderCreate) -> None:
        payment = payload.payment
        if payment is None:
            return
        payment_no = (payment.payment_no or "").strip()
        if payment_no and self.db.execute(
            select(Payment.id).where(Payment.payment_no == payment_no).limit(1)
        ).scalar_one_or_none():
            raise ConflictError("支付流水号已存在")
        self.db.add(
            Payment(
                order_id=order.id,
                payment_no=payment_no or self._generate_payment_no(),
                payment_method=payment.payment_method,
                amount=round(float(payment.amount), 2),
                payment_status=payment.payment_status,
                paid_at=payment.paid_at,
                transaction_no=payment.transaction_no,
            )
        )

    def _generate_order_no(self) -> str:
        """生成订单号：ORD + 时间戳 + 3 位序号，冲突时追加 uuid 后缀。"""
        now = datetime.now(timezone.utc)
        for _ in range(5):
            candidate = f"ORD{now:%Y%m%d%H%M%S}{random.randint(0, 999):03d}"
            if self.repo.get_by(order_no=candidate) is None:
                return candidate
        return f"ORD{now:%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}"

    @staticmethod
    def _generate_payment_no() -> str:
        now = datetime.now(timezone.utc)
        return f"PAY{now:%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}"
