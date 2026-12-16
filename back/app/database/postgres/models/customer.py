"""客户与会员表模型（对应 public.customers / customer_memberships）。

- Customer：客户档案，customer_no 唯一；account_user_id 可唯一绑定登录用户，
  保存姓名、性别、联系方式、公司、地址、来源、等级、启用状态与备注。
- CustomerMembership：客户会员信息，每位客户最多一条（customer_id 唯一），
  记录会员等级、积分 points、成长值 growth_value、有效期与状态，
  积分和成长值均通过 CHECK 约束保证非负。
时间戳字段由 TimestampMixin 提供。

核心流程：
1. 客户表映射（Customer）
映射 public.customers
通过 __tablename__ 声明客户表并继承 TimestampMixin，定义唯一 customer_no、可唯一绑定登录用户的外键 account_user_id，以及姓名、性别、联系方式、公司、地址、来源、等级、状态与备注字段。

2. 会员表映射（CustomerMembership）
映射 public.customer_memberships
通过 __tablename__ 声明会员表并继承 TimestampMixin，定义客户外键（级联删除）、会员等级、积分、成长值、有效期与状态字段。

3. 约束与索引（__table_args__）
保障客户与会员数据质量
客户表为编号、手机号、邮箱与绑定账号建立唯一约束和索引；会员表通过 customer_id 唯一约束限制每位客户一条记录，并用 CHECK 约束保证积分与成长值非负。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base, TimestampMixin


# 客户表模型
class Customer(Base, TimestampMixin):
    __tablename__ = "customers"
    __table_args__ = (
        # 客户编号唯一
        UniqueConstraint("customer_no", name="uq_customers_customer_no"),
        # 按手机号、邮箱、绑定账号检索的索引
        Index("ix_customers_phone", "phone"),
        Index("ix_customers_email", "email"),
        Index("ix_customers_account_user_id", "account_user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 绑定的登录用户 ID（唯一），用户删除时置空
    account_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL"),
        unique=True,
        nullable=True,
    )
    # 客户编号
    customer_no: Mapped[str] = mapped_column(String(50), nullable=False)
    # 客户姓名
    customer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    # 性别
    gender: Mapped[int | None] = mapped_column(Integer, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # 所属公司
    company: Mapped[str | None] = mapped_column(String(150), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 客户来源
    customer_source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # 客户等级
    customer_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # 状态: 1 启用 / 0 停用
    status: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    remark: Mapped[str | None] = mapped_column(Text, nullable=True)


# 客户会员表模型
class CustomerMembership(Base, TimestampMixin):
    __tablename__ = "customer_memberships"
    __table_args__ = (
        # 每个客户仅一条会员记录
        UniqueConstraint("customer_id", name="uq_customer_memberships_customer_id"),
        # 积分与成长值不得为负
        CheckConstraint("points >= 0", name="ck_membership_points_nonnegative"),
        CheckConstraint("growth_value >= 0", name="ck_membership_growth_nonnegative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 所属客户，随客户记录级联删除
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False
    )
    # 会员等级
    membership_level: Mapped[str] = mapped_column(String(30), nullable=False)
    # 会员积分
    points: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # 成长值
    growth_value: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    # 会员有效期开始时间
    start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 会员有效期截止时间
    expire_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 状态: 1 有效 / 0 失效
    status: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
