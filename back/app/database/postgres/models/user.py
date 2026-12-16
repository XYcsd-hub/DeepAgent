"""用户表模型（对应 public.users）。

系统用户账号模型：username 与 email 各自唯一，保存密码哈希、手机号、头像、
用户类型 user_type（默认 staff）、启用状态 status（默认 1）与最近登录时间。
用户的角色与权限通过 user_roles / role_permissions 关联表维护。
时间戳字段由 TimestampMixin 提供。

核心流程：
1. 表映射（User）
映射 public.users
通过 __tablename__ 声明用户表并继承 TimestampMixin，以用户名与邮箱唯一约束、手机号索引管理系统账号。

2. 字段定义（User.*）
描述用户账号属性
定义 username、password_hash、email、phone、avatar、user_type（默认 staff）、status（默认 1）与 last_login_at 字段。

3. 兼容属性与表示（is_active / hashed_password / role / full_name / __repr__）
兼容旧脚手架访问方式
提供映射到 status 与 password_hash 的读写属性，以及仅存于实例内存的 role、full_name 别名属性和调试用对象字符串表示。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base, TimestampMixin

# TimestampMixin 是 SQLAlchemy 中常见的一个混入类（Mixin），主要用于复用数据库表中的时间字段
# 用户表模型
class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        # 用户名、邮箱唯一
        UniqueConstraint("username", name="uq_users_username"),
        UniqueConstraint("email", name="uq_users_email"),
        Index("ix_users_phone", "phone"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 登录用户名
    username: Mapped[str] = mapped_column(String(50), nullable=False)
    # 密码哈希值
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    avatar: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 用户类型，默认 staff
    user_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="staff"
    )
    # 状态: 1 启用 / 0 停用
    status: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    # 最近登录时间
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ------------------------------------------------------------------
    # 兼容旧脚手架的只读/别名属性（不映射为数据库列）。
    # 业务阶段会逐步改用 user_type/status 与 RBAC 关联表。
    # ------------------------------------------------------------------
    # 是否启用（映射到 status == 1）
    @property
    def is_active(self) -> bool:
        return self.status == 1

    @is_active.setter
    def is_active(self, value: bool) -> None:
        self.status = 1 if value else 0

    # 密码哈希别名（映射到 password_hash）
    @property
    def hashed_password(self) -> str:
        return self.password_hash

    @hashed_password.setter
    def hashed_password(self, value: str) -> None:
        self.password_hash = value

    # 主角色名称别名（仅存于实例内存属性）
    @property
    def role(self) -> str | None:
        return getattr(self, "_primary_role", None)

    @role.setter
    def role(self, value: str | None) -> None:
        self._primary_role = value

    # 显示名称别名（仅存于实例内存属性）
    @property
    def full_name(self) -> str | None:
        return getattr(self, "_display_name", None)

    @full_name.setter
    def full_name(self, value: str | None) -> None:
        self._display_name = value

    # 调试用对象字符串表示
    def __repr__(self) -> str:  # pragma: no cover
        return f"<User id={self.id} username={self.username!r}>"
