"""订单服务：orders / order_items / payments 的查询、创建、修改与取消。

严格使用 24 表结构：
- 订单状态使用 orders.order_status；
- 商品明细写入 order_items；
- 支付记录写入 payments；
- 不使用 currency / receiver_name / receiver_phone / placed_at 等不存在的列。

核心功能：
1. 订单查询：分页筛选、按 ID/订单号查询、商品明细与支付记录读取及批量序列化。
2. 订单创建与修改：校验客户与订单号唯一性，写入明细与支付记录，限制已发货订单修改。
3. 订单取消：仅待付款/已付款可取消，已付款时自动创建待审核退款单。
4. 订单时间线：根据支付/物流节点构建订单状态进度节点。

核心流程：
1. 订单查询（OrderService.list_orders / get_order / to_out / to_out_many）
读取订单与明细
按状态、客户、登录用户与关键字过滤分页查询，关键字匹配订单号、客户手机号与姓名；批量序列化时一次性加载 order_items 与 payments 避免 N+1。

2. 订单创建（OrderService.create_order / _replace_items / _create_payment）
写入订单主数据
校验客户存在与订单号唯一，计算应付金额后写入 orders，flush 后重建 order_items 并按需写入 payments。

3. 订单修改（OrderService.update_order）
校验状态后更新
已取消/已退款不可修改，已发货/已签收/已完成仅允许改备注，禁止直接改为已取消；金额变动时自动重算应付金额并替换商品明细。

4. 订单取消（OrderService.cancel_order）
取消并生成退款
仅待付款/已付款可取消，存在已付金额时创建 PENDING 退款单，将订单置为 CANCELLED 并把取消原因追加到备注。

5. 订单时间线（OrderService.get_timeline）
展示状态进度
结合支付记录与最新物流的发货/签收时间构建标准状态节点（待付款→已付款→已发货→已签收→已完成），并追加退款中/已退款节点。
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


# 订单数据访问仓库
class OrderRepository(BaseRepository[Order]):
    """订单数据访问。"""

    model = Order


# 订单业务服务
class OrderService:
    """订单业务逻辑。"""

    # 初始化订单服务，保存数据库会话与仓库
    def __init__(self, db: Session) -> None:
        """初始化订单服务。"""
        self.db = db
        self.repo = OrderRepository(db)

    # ------------------------------------------------------------------ 查询
    # 分页查询订单列表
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

        # 按登录用户过滤时需关联客户表
        if user_id is not None:
            stmt = stmt.join(Customer, Customer.id == Order.customer_id)
            count_stmt = count_stmt.join(Customer, Customer.id == Order.customer_id)
            conditions.append(Customer.account_user_id == user_id)
            need_customer_join = True

        # 关键字匹配订单号、客户手机号或客户姓名
        if keyword:
            pattern = f"%{keyword.strip()}%"
            # 尚未关联客户表时补一个外连接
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

    # 按 ID 获取订单，不存在时抛出 404
    def get_order(self, order_id: int) -> Order:
        """按 ID 获取订单。"""
        return self.repo.get_or_404(order_id, f"订单不存在: {order_id}")

    # 按订单号查询订单（不存在返回 None）
    def get_order_by_no(self, order_no: str) -> Order | None:
        """按订单号查询订单。"""
        return self.repo.get_by(order_no=order_no.strip())

    # 查询订单的商品明细列表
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

    # 查询订单的支付记录列表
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

    # 单个订单转为输出模型
    def to_out(self, order: Order) -> OrderOut:
        """ORM 订单 → 输出模型（附带商品明细与支付记录）。"""
        return self._build_out(
            order, self.get_items(order.id), self.get_payments(order.id)
        )

    # 批量转换订单，避免 N+1 查询
    def to_out_many(self, orders: Sequence[Order]) -> list[OrderOut]:
        """批量序列化订单，避免列表接口逐条查询 items/payments（N+1）。"""
        order_list = list(orders)
        if not order_list:
            return []
        ids = [order.id for order in order_list]
        items_by: dict[int, list[OrderItem]] = {}
        payments_by: dict[int, list[Payment]] = {}
        # 一次性查询所有订单的明细并按订单 ID 分组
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
        # 一次性查询所有订单的支付记录并按订单 ID 分组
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

    # 根据订单与其明细/支付记录构造输出模型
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
    # 创建订单及商品明细/支付记录
    def create_order(self, payload: OrderCreate) -> Order:
        """创建订单，订单号为空时自动生成；商品写入 order_items。"""
        customer = self.db.get(Customer, payload.customer_id)
        if customer is None:
            raise NotFoundError(f"客户不存在: {payload.customer_id}")

        # 显式传入订单号时校验唯一，否则自动生成
        order_no = (payload.order_no or "").strip()
        if order_no:
            if self.repo.get_by(order_no=order_no) is not None:
                raise ConflictError("订单号已存在")
        else:
            order_no = self._generate_order_no()

        # 统一金额精度，并计算应付金额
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
        # 先 flush 获取订单主键，再写入明细与支付记录
        self.db.flush()
        self._replace_items(order.id, payload.items)
        if payload.payment is not None:
            self._create_payment(order, payload)
        self.db.commit()
        self.db.refresh(order)
        return order

    # 修改订单信息
    def update_order(self, order_id: int, payload: OrderUpdate) -> Order:
        """修改订单。取消订单请使用 cancel_order，避免绕过业务规则。"""
        order = self.get_order(order_id)
        data = payload.model_dump(exclude_unset=True)
        items = data.pop("items", None)

        # 已取消/已退款订单不可修改
        if order.order_status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED):
            raise BusinessError("订单已取消或已退款，不可修改")
        # 已发货/已签收/已完成订单仅允许改备注
        if order.order_status in (
            OrderStatus.SHIPPED,
            OrderStatus.DELIVERED,
            OrderStatus.COMPLETED,
        ):
            changes = set(data) | ({"items"} if items is not None else set())
            if changes - {"remark"}:
                raise BusinessError("订单已发货或已完成，仅允许修改备注")

        # 禁止通过更新接口直接取消订单
        if (
            data.get("order_status") == OrderStatus.CANCELLED
            and order.order_status != OrderStatus.CANCELLED
        ):
            raise BusinessError("请使用取消接口取消订单")

        # 金额变动且未显式给出应付金额时自动重算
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

        # 金额字段统一保留两位小数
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
        # 传了商品明细时整体替换旧明细
        if items is not None:
            self._replace_items(
                order.id,
                [OrderItemCreate(**item) if isinstance(item, dict) else item for item in items],
            )
        self.db.commit()
        self.db.refresh(order)
        return order

    # 取消订单并按需创建退款单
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
        # 支付状态为已支付但实付金额为空时，按应付金额兜底
        if paid_amount <= 0 and order.payment_status == "paid":
            paid_amount = payable_amount
        refund_amount = round(min(paid_amount, payable_amount), 2)
        # 存在已付金额时自动生成待审核退款单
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
        # 把取消原因追加到订单备注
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
    # 构建订单状态节点时间线
    def get_timeline(self, order_id: int) -> OrderTimelineResponse:
        """构建订单状态节点时间线。"""
        order = self.get_order(order_id)
        payments = self.get_payments(order.id)
        payment = payments[-1] if payments else None
        # 查询订单最新物流记录以获取发货/签收时间
        logistics = self.db.execute(
            select(Logistics)
            .where(Logistics.order_id == order.id)
            .order_by(Logistics.id.desc())
            .limit(1)
        ).scalar_one_or_none()

        created_at = order.created_at
        status = order.order_status
        # 已取消订单只展示创建与取消两个节点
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

        # rank 表示当前已完成到哪个标准状态节点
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
        # 退款类状态追加对应节点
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
    # 删除并重建订单商品明细
    def _replace_items(self, order_id: int, items: list[OrderItemCreate]) -> None:
        self.db.execute(
            OrderItem.__table__.delete().where(OrderItem.order_id == order_id)
        )
        for item in items:
            # 未提供小计金额时按数量 * 单价计算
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

    # 创建订单附带的支付记录
    def _create_payment(self, order: Order, payload: OrderCreate) -> None:
        payment = payload.payment
        if payment is None:
            return
        payment_no = (payment.payment_no or "").strip()
        # 显式支付流水号时校验唯一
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

    # 生成唯一订单号
    def _generate_order_no(self) -> str:
        """生成订单号：ORD + 时间戳 + 3 位序号，冲突时追加 uuid 后缀。"""
        now = datetime.now(timezone.utc)
        # 最多重试 5 次，冲突时回退到 uuid 后缀
        for _ in range(5):
            candidate = f"ORD{now:%Y%m%d%H%M%S}{random.randint(0, 999):03d}"
            if self.repo.get_by(order_no=candidate) is None:
                return candidate
        return f"ORD{now:%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}"

    # 生成唯一支付流水号
    @staticmethod
    def _generate_payment_no() -> str:
        now = datetime.now(timezone.utc)
        return f"PAY{now:%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}"
