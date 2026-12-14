"""用户表模型（对应 public.users）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base, TimestampMixin

# TimestampMixin 是 SQLAlchemy 中常见的一个混入类（Mixin），主要用于复用数据库表中的时间字段
class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("username", name="uq_users_username"),
        UniqueConstraint("email", name="uq_users_email"),
        Index("ix_users_phone", "phone"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    avatar: Mapped[str | None] = mapped_column(String(255), nullable=True)
    user_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="staff"
    )
    status: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ------------------------------------------------------------------
    # 兼容旧脚手架的只读/别名属性（不映射为数据库列）。
    # 业务阶段会逐步改用 user_type/status 与 RBAC 关联表。
    # ------------------------------------------------------------------
    @property
    def is_active(self) -> bool:
        return self.status == 1

    @is_active.setter
    def is_active(self, value: bool) -> None:
        self.status = 1 if value else 0

    @property
    def hashed_password(self) -> str:
        return self.password_hash

    @hashed_password.setter
    def hashed_password(self, value: str) -> None:
        self.password_hash = value

    @property
    def role(self) -> str | None:
        return getattr(self, "_primary_role", None)

    @role.setter
    def role(self, value: str | None) -> None:
        self._primary_role = value

    @property
    def full_name(self) -> str | None:
        return getattr(self, "_display_name", None)

    @full_name.setter
    def full_name(self, value: str | None) -> None:
        self._display_name = value

    def __repr__(self) -> str:  # pragma: no cover
        return f"<User id={self.id} username={self.username!r}>"
