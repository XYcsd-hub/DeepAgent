"""角色、权限与关联表模型（RBAC）。

对应 public.roles / permissions / user_roles / role_permissions 四张表。

- Role：角色，role_code 唯一，保存角色名称与描述。
- Permission：权限项，permission_code 唯一，按 resource（资源）与 action（操作）描述。
- UserRole：用户角色关联表，(user_id, role_id) 唯一，随用户或角色删除级联删除。
- RolePermission：角色权限关联表，(role_id, permission_id) 唯一，随角色或权限删除级联删除。
Role/Permission 带 TimestampMixin 时间戳字段。

核心流程：
1. 角色表映射（Role）
映射 public.roles
通过 __tablename__ 声明角色表并继承 TimestampMixin，定义唯一 role_code、角色名称与描述字段。

2. 权限表映射（Permission）
映射 public.permissions
通过 __tablename__ 声明权限表并继承 TimestampMixin，定义唯一 permission_code、权限名称、资源 resource、操作 action 与描述字段。

3. 关联表映射（UserRole / RolePermission）
映射 public.user_roles / role_permissions
分别通过 (user_id, role_id) 与 (role_id, permission_id) 唯一约束维护用户角色、角色权限多对多关系，外键均随主体记录级联删除。

4. 导出清单（__all__）
统一模块导出
通过 __all__ 声明 Role、Permission、UserRole、RolePermission 四个模型类，供模型包汇总导出。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base, TimestampMixin


# 角色表模型
class Role(Base, TimestampMixin):
    __tablename__ = "roles"
    __table_args__ = (
        # 角色编码唯一
        UniqueConstraint("role_code", name="uq_roles_role_code"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 角色名称
    role_name: Mapped[str] = mapped_column(String(50), nullable=False)
    # 角色编码（唯一标识）
    role_code: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)


# 权限表模型
class Permission(Base, TimestampMixin):
    __tablename__ = "permissions"
    __table_args__ = (
        # 权限编码唯一
        UniqueConstraint("permission_code", name="uq_permissions_code"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 权限名称
    permission_name: Mapped[str] = mapped_column(String(100), nullable=False)
    # 权限编码（唯一标识）
    permission_code: Mapped[str] = mapped_column(String(100), nullable=False)
    # 资源标识
    resource: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # 操作标识（如 read/write/delete）
    action: Mapped[str | None] = mapped_column(String(50), nullable=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)


# 用户角色关联表模型
class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (
        # 同一用户对同一角色仅一条关联
        UniqueConstraint("user_id", "role_id", name="uq_user_roles_user_role"),
        Index("ix_user_roles_role_id", "role_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 用户 ID，随用户删除级联删除
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # 角色 ID，随角色删除级联删除
    role_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


# 角色权限关联表模型
class RolePermission(Base):
    __tablename__ = "role_permissions"
    __table_args__ = (
        # 同一角色对同一权限仅一条关联
        UniqueConstraint(
            "role_id", "permission_id", name="uq_role_permissions_role_permission"
        ),
        Index("ix_role_permissions_permission_id", "permission_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 角色 ID，随角色删除级联删除
    role_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False
    )
    # 权限 ID，随权限删除级联删除
    permission_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


__all__ = [
    "Role",
    "Permission",
    "UserRole",
    "RolePermission",
]
