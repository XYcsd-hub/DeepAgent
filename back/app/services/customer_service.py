"""客户服务：客户资料、会员信息、客户订单与历史记录聚合。

严格使用 24 表中的 ``customers`` 与 ``customer_memberships``：
- 客户主档只写 customers 的字段；
- 会员等级、积分、成长值、有效期写入 customer_memberships；
- 登录用户与客户的关联使用 customers.account_user_id。
"""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.constants import Roles
from app.core.exceptions import BusinessError, ConflictError, ForbiddenError, NotFoundError
from app.database.postgres.models import (
    Complaint,
    Conversation,
    Customer,
    CustomerMembership,
    Message,
    Order,
    Refund,
    Ticket,
    User,
)
from app.database.postgres.repositories.base import BaseRepository
from app.dependencies import user_roles
from app.schemas.complaint import ComplaintOut
from app.schemas.customer import (
    CustomerCreate,
    CustomerHistoryOut,
    CustomerMembershipOut,
    CustomerOut,
    CustomerUpdate,
)
from app.schemas.order import OrderOut
from app.schemas.refund import RefundOut
from app.schemas.ticket import TicketOut
from app.services.complaint_service import ComplaintService
from app.services.order_service import OrderService
from app.services.refund_service import RefundService
from app.services.ticket_service import TicketService

_MEMBERSHIP_FIELDS = (
    "membership_level",
    "points",
    "growth_value",
    "membership_start_at",
    "membership_expire_at",
    "membership_status",
)


class CustomerRepository(BaseRepository[Customer]):
    """客户数据访问。"""

    model = Customer


class CustomerService:
    """客户管理业务逻辑。"""

    def __init__(self, db: Session) -> None:
        """初始化客户服务。"""
        self.db = db
        self.repo = CustomerRepository(db)

    # ------------------------------------------------------------------ 查询
    def list_customers(
        self,
        *,
        page: int = 1,
        page_size: int = 10,
        keyword: str | None = None,
        membership_level: str | None = None,
        account_user_id: int | None = None,
    ) -> tuple[Sequence[Customer], int]:
        """分页查询客户，支持姓名/手机号/编号/邮箱与会员等级过滤。"""
        conditions: list[Any] = []
        if keyword:
            pattern = f"%{keyword.strip()}%"
            conditions.append(
                or_(
                    Customer.customer_name.ilike(pattern),
                    Customer.phone.ilike(pattern),
                    Customer.customer_no.ilike(pattern),
                    Customer.email.ilike(pattern),
                )
            )
        if membership_level:
            conditions.append(
                Customer.id.in_(
                    select(CustomerMembership.customer_id).where(
                        CustomerMembership.membership_level == membership_level
                    )
                )
            )
        if account_user_id is not None:
            conditions.append(Customer.account_user_id == account_user_id)

        stmt = select(Customer).where(*conditions)
        count_stmt = select(func.count(Customer.id)).where(*conditions)
        total = self.db.execute(count_stmt).scalar_one()
        stmt = (
            stmt.order_by(Customer.id.desc())
            .offset((max(page, 1) - 1) * page_size)
            .limit(page_size)
        )
        return self.db.execute(stmt).scalars().all(), total

    def get_customer(self, customer_id: int) -> Customer:
        """按 ID 获取客户，不存在抛 NotFoundError。"""
        return self.repo.get_or_404(customer_id, f"客户不存在: {customer_id}")

    def get_membership(self, customer_id: int) -> CustomerMembership | None:
        """读取客户会员信息。"""
        return self.db.execute(
            select(CustomerMembership).where(
                CustomerMembership.customer_id == customer_id
            )
        ).scalar_one_or_none()

    def to_out(self, customer: Customer) -> CustomerOut:
        """ORM 客户 → 输出模型（附带会员信息）。"""
        return self._build_out(customer, self.get_membership(customer.id))

    def to_out_many(self, customers: Sequence[Customer]) -> list[CustomerOut]:
        """批量序列化客户，避免列表接口逐条查询会员信息（N+1）。"""
        customer_list = list(customers)
        if not customer_list:
            return []
        ids = [customer.id for customer in customer_list]
        memberships = {
            membership.customer_id: membership
            for membership in (
                self.db.execute(
                    select(CustomerMembership).where(
                        CustomerMembership.customer_id.in_(ids)
                    )
                )
                .scalars()
                .all()
            )
        }
        return [
            self._build_out(customer, memberships.get(customer.id))
            for customer in customer_list
        ]

    @staticmethod
    def _build_out(
        customer: Customer, membership: CustomerMembership | None
    ) -> CustomerOut:
        return CustomerOut(
            id=customer.id,
            customer_no=customer.customer_no,
            account_user_id=customer.account_user_id,
            customer_name=customer.customer_name,
            gender=customer.gender,
            phone=customer.phone,
            email=customer.email,
            company=customer.company,
            address=customer.address,
            customer_source=customer.customer_source,
            customer_level=customer.customer_level,
            status=customer.status,
            remark=customer.remark,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
            membership=(
                CustomerMembershipOut.model_validate(membership)
                if membership is not None
                else None
            ),
        )

    # ------------------------------------------------------------------ 写入
    def create_customer(self, payload: CustomerCreate) -> Customer:
        """创建客户，客户编号为空时自动生成；可选同时创建会员信息。"""
        data = payload.model_dump()
        membership_data = {
            field: data.pop(field) for field in _MEMBERSHIP_FIELDS if field in data
        }
        customer_no = (data.pop("customer_no", None) or "").strip()
        if customer_no:
            if self.repo.get_by(customer_no=customer_no) is not None:
                raise ConflictError("客户编号已存在")
        else:
            customer_no = self._generate_customer_no()

        account_user_id = data.get("account_user_id")
        if account_user_id is not None:
            self._validate_link_user(account_user_id)

        customer = Customer(customer_no=customer_no, **data)
        self.db.add(customer)
        self.db.flush()

        if membership_data.get("membership_level"):
            self.db.add(self._build_membership(customer.id, membership_data))

        self.db.commit()
        self.db.refresh(customer)
        return customer

    def update_customer(self, customer_id: int, payload: CustomerUpdate) -> Customer:
        """更新客户资料，并按需新增/更新会员信息。"""
        customer = self.get_customer(customer_id)
        data = payload.model_dump(exclude_unset=True)
        membership_data = {
            field: data.pop(field) for field in _MEMBERSHIP_FIELDS if field in data
        }

        account_user_id = data.get("account_user_id")
        if account_user_id is not None and account_user_id != customer.account_user_id:
            self._validate_link_user(account_user_id, exclude_customer_id=customer.id)

        for key, value in data.items():
            if hasattr(customer, key):
                setattr(customer, key, value)

        if membership_data:
            membership = self.get_membership(customer.id)
            if membership is None:
                if not membership_data.get("membership_level"):
                    raise BusinessError("新增会员信息时必须提供 membership_level")
                self.db.add(self._build_membership(customer.id, membership_data))
            else:
                self._apply_membership(membership, membership_data)

        self.db.commit()
        self.db.refresh(customer)
        return customer

    def delete_customer(self, customer_id: int) -> None:
        """删除客户；存在关联订单/退款/投诉/工单时禁止删除。"""
        customer = self.get_customer(customer_id)
        related = {
            "订单": Order,
            "退款": Refund,
            "投诉": Complaint,
            "工单": Ticket,
        }
        for label, model in related.items():
            count = self.db.execute(
                select(func.count(model.id)).where(model.customer_id == customer.id)
            ).scalar_one()
            if count:
                raise ConflictError(f"客户存在 {count} 条关联{label}，无法删除")
        self.repo.delete(customer)

    # ------------------------------------------------------------------ 关联数据
    def get_customer_orders(
        self, customer_id: int, *, page: int = 1, page_size: int = 10
    ) -> tuple[Sequence, int]:
        """查询客户名下订单（分页）。"""
        self.get_customer(customer_id)
        return OrderService(self.db).list_orders(
            page=page, page_size=page_size, customer_id=customer_id
        )

    def get_history(self, customer_id: int, *, limit: int = 5) -> CustomerHistoryOut:
        """聚合客户最近订单、工单、退款与投诉。"""
        customer = self.get_customer(customer_id)
        orders, _ = OrderService(self.db).list_orders(
            page=1, page_size=limit, customer_id=customer_id
        )
        tickets, _ = TicketService(self.db).list_tickets(
            page=1, page_size=limit, customer_id=customer_id
        )
        refunds, _ = RefundService(self.db).list_refunds(
            page=1, page_size=limit, customer_id=customer_id
        )
        complaints, _ = ComplaintService(self.db).list_complaints(
            page=1, page_size=limit, customer_id=customer_id
        )

        conversations = list(
            self.db.execute(
                select(Conversation)
                .where(Conversation.customer_id == customer_id)
                .order_by(Conversation.created_at.desc(), Conversation.id.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        conversation_ids = [item.id for item in conversations]
        messages = (
            list(
                self.db.execute(
                    select(Message)
                    .where(Message.conversation_id.in_(conversation_ids))
                    .order_by(Message.created_at.desc(), Message.id.desc())
                    .limit(limit)
                )
                .scalars()
                .all()
            )
            if conversation_ids
            else []
        )

        return CustomerHistoryOut(
            customer=self.to_out(customer),
            orders=[OrderOut.model_validate(item) for item in orders],
            tickets=[TicketOut.model_validate(item) for item in tickets],
            refunds=[RefundOut.model_validate(item) for item in refunds],
            complaints=[ComplaintOut.model_validate(item) for item in complaints],
            conversations=[
                {
                    "id": item.id,
                    "session_id": item.session_id,
                    "title": item.title,
                    "status": item.status,
                    "created_at": item.created_at,
                }
                for item in conversations
            ],
            messages=[
                {
                    "id": item.id,
                    "conversation_id": item.conversation_id,
                    "role": item.role,
                    "content": item.content,
                    "created_at": item.created_at,
                }
                for item in messages
            ],
        )

    # ------------------------------------------------------------------ 权限辅助
    def get_customer_id_for_user(self, user: User) -> int | None:
        """返回登录用户通过 account_user_id 关联的客户 ID。"""
        roles = set(user_roles(user))
        if roles & set(Roles.STAFF):
            return None
        if Roles.CUSTOMER not in roles:
            return None
        stmt = (
            select(Customer.id)
            .where(Customer.account_user_id == user.id)
            .limit(1)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def assert_customer_access(self, user: User, customer_id: int | None) -> None:
        """校验 customer 角色只能访问自己的数据；未绑定客户时按拒绝处理。"""
        roles = set(user_roles(user))
        if roles & set(Roles.STAFF):
            return
        if Roles.CUSTOMER not in roles:
            return
        own_customer_id = self.get_customer_id_for_user(user)
        if own_customer_id is None:
            raise ForbiddenError("账号未绑定客户资料，无法访问客户数据")
        if customer_id is not None and own_customer_id != customer_id:
            raise ForbiddenError("只能访问自己的客户数据")

    def resolve_list_customer_id(self, user: User) -> int | None:
        """列表查询的客户过滤条件：customer 角色返回自身客户 ID。"""
        return self.get_customer_id_for_user(user)

    # ------------------------------------------------------------------ 内部
    def _validate_link_user(
        self, user_id: int, exclude_customer_id: int | None = None
    ) -> None:
        """校验关联用户存在且未被其他客户绑定。"""
        user = self.db.get(User, user_id)
        if user is None:
            raise NotFoundError(f"关联用户不存在: {user_id}")
        stmt = select(Customer.id).where(Customer.account_user_id == user_id)
        if exclude_customer_id is not None:
            stmt = stmt.where(Customer.id != exclude_customer_id)
        if self.db.execute(stmt.limit(1)).scalar_one_or_none() is not None:
            raise ConflictError("该用户已绑定其他客户档案")

    def _build_membership(
        self, customer_id: int, data: dict[str, Any]
    ) -> CustomerMembership:
        return CustomerMembership(
            customer_id=customer_id,
            membership_level=data["membership_level"],
            points=data.get("points", 0),
            growth_value=data.get("growth_value", 0),
            start_at=data.get("membership_start_at"),
            expire_at=data.get("membership_expire_at"),
            status=data.get("membership_status", 1),
        )

    @staticmethod
    def _apply_membership(
        membership: CustomerMembership, data: dict[str, Any]
    ) -> None:
        if data.get("membership_level") is not None:
            membership.membership_level = data["membership_level"]
        if data.get("points") is not None:
            membership.points = data["points"]
        if data.get("growth_value") is not None:
            membership.growth_value = data["growth_value"]
        if "membership_start_at" in data:
            membership.start_at = data["membership_start_at"]
        if "membership_expire_at" in data:
            membership.expire_at = data["membership_expire_at"]
        if data.get("membership_status") is not None:
            membership.status = data["membership_status"]

    def _generate_customer_no(self) -> str:
        """生成客户编号：CUS + 时间戳 + 随机后缀。"""
        now = datetime.now(timezone.utc)
        for _ in range(5):
            candidate = f"CUS{now:%Y%m%d%H%M%S}{random.randint(0, 999):03d}"
            if self.repo.get_by(customer_no=candidate) is None:
                return candidate
        return f"CUS{now:%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}"
