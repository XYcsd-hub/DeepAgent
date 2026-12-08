"""用户服务：后台用户查询、创建、更新、删除与密码重置。

角色通过 user_roles 关联表维护；users 表只保存账号与状态。
"""

from __future__ import annotations

import secrets
from typing import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import Roles, UserStatus
from app.core.exceptions import BusinessError, ConflictError, NotFoundError
from app.core.security import hash_password
from app.database.postgres.models import Role, User, UserRole
from app.database.postgres.repositories.base import BaseRepository
from app.dependencies import attach_rbac, attach_rbac_bulk, load_role_codes
from app.schemas.user import SelfProfileUpdate, UserCreate, UserUpdate


class UserRepository(BaseRepository[User]):
    """用户数据访问。"""

    model = User


class UserService:
    """用户管理业务逻辑。"""

    def __init__(self, db: Session) -> None:
        """初始化用户服务。"""
        self.db = db
        self.repo = UserRepository(db)

    # ------------------------------------------------------------------ 查询
    def list_users(
        self,
        *,
        page: int = 1,
        page_size: int = 10,
        keyword: str | None = None,
        role_code: str | None = None,
        status: int | None = None,
    ) -> tuple[Sequence[User], int]:
        """分页查询用户，支持关键字、角色编码与状态过滤。"""
        conditions = []
        if keyword:
            pattern = f"%{keyword.strip()}%"
            conditions.append(
                or_(
                    User.username.ilike(pattern),
                    User.email.ilike(pattern),
                    User.phone.ilike(pattern),
                )
            )
        if role_code:
            conditions.append(
                User.id.in_(
                    select(UserRole.user_id)
                    .join(Role, Role.id == UserRole.role_id)
                    .where(Role.role_code == role_code)
                )
            )
        if status is not None:
            conditions.append(User.status == status)

        stmt = select(User).where(*conditions)
        count_stmt = select(func.count(User.id)).where(*conditions)
        total = self.db.execute(count_stmt).scalar_one()
        stmt = (
            stmt.order_by(User.id.desc())
            .offset((max(page, 1) - 1) * page_size)
            .limit(page_size)
        )
        users = list(self.db.execute(stmt).scalars().all())
        attach_rbac_bulk(users, self.db)
        return users, total

    def get_user(self, user_id: int) -> User:
        """按 ID 获取用户，不存在抛 NotFoundError。"""
        user = self.repo.get_or_404(user_id, f"用户不存在: {user_id}")
        return attach_rbac(user, self.db)

    def get_by_id(self, user_id: int) -> User | None:
        """按 ID 查询用户（不存在返回 None）。"""
        if user_id <= 0:
            return None
        user = self.db.get(User, user_id)
        return attach_rbac(user, self.db) if user is not None else None

    # ------------------------------------------------------------------ 写入
    def create_user(self, payload: UserCreate) -> User:
        """管理员创建用户。"""
        username = payload.username.strip()
        email = payload.email.strip().lower() if payload.email else None
        if self._identity_exists(username=username):
            raise ConflictError("用户名已存在")
        if email and self._identity_exists(email=email):
            raise ConflictError("邮箱已存在")

        roles = self._resolve_roles(payload.role_codes)
        user = User(
            username=username,
            email=email,
            password_hash=hash_password(payload.password),
            phone=payload.phone,
            avatar=payload.avatar,
            user_type=payload.user_type,
            status=payload.status,
        )
        try:
            self.db.add(user)
            self.db.flush()
            for role in roles:
                self.db.add(UserRole(user_id=user.id, role_id=role.id))
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("用户名或邮箱已存在") from exc
        self.db.refresh(user)
        return attach_rbac(user, self.db)

    def update_user(self, user_id: int, payload: UserUpdate) -> User:
        """更新用户资料与角色。"""
        user = self.get_user(user_id)
        data = payload.model_dump(exclude_unset=True)
        role_codes = data.pop("role_codes", None)

        email = data.get("email")
        if email is not None:
            email = email.strip().lower()
            conflict = self.db.execute(
                select(User).where(func.lower(User.email) == email, User.id != user.id)
            ).scalar_one_or_none()
            if conflict is not None:
                raise ConflictError("邮箱已被其他用户使用")
            data["email"] = email

        for key, value in data.items():
            if value is not None and hasattr(user, key):
                setattr(user, key, value)

        if role_codes is not None:
            roles = self._resolve_roles(role_codes)
            self.db.execute(
                UserRole.__table__.delete().where(UserRole.user_id == user.id)
            )
            for role in roles:
                self.db.add(UserRole(user_id=user.id, role_id=role.id))

        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("更新用户失败：数据冲突") from exc
        self.db.refresh(user)
        return attach_rbac(user, self.db)

    def update_self(self, user_id: int, payload: SelfProfileUpdate) -> User:
        """当前用户更新自己的联系方式（邮箱/手机号/头像）。"""
        user = self.get_user(user_id)
        data = payload.model_dump(exclude_unset=True)

        email = data.get("email")
        if email is not None:
            email = email.strip().lower()
            conflict = self.db.execute(
                select(User).where(func.lower(User.email) == email, User.id != user.id)
            ).scalar_one_or_none()
            if conflict is not None:
                raise ConflictError("邮箱已被其他用户使用")
            data["email"] = email

        for key in ("email", "phone", "avatar"):
            if key in data:
                setattr(user, key, data[key])

        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("更新资料失败：数据冲突") from exc
        self.db.refresh(user)
        return attach_rbac(user, self.db)

    def delete_user(self, user_id: int, *, operator_id: int | None = None) -> None:
        """删除用户；禁止删除当前登录账号，关联业务数据时拒绝删除。"""
        user = self.get_user(user_id)
        if operator_id is not None and user.id == operator_id:
            raise BusinessError("不能删除当前登录账号")
        try:
            self.repo.delete(user)
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError(
                "该用户存在关联业务数据，无法删除，请改为禁用"
            ) from exc

    def reset_password(
        self, user_id: int, new_password: str | None = None
    ) -> tuple[User, str | None]:
        """重置密码，未指定时生成随机密码。

        返回 ``(用户, 自动生成的密码或 None)``。
        """
        user = self.get_user(user_id)
        generated: str | None = None
        if not new_password:
            generated = secrets.token_urlsafe(9)
            new_password = generated
        if len(new_password) < 6:
            raise BusinessError("密码长度不能少于 6 位")

        user.password_hash = hash_password(new_password)
        self.db.commit()
        self.db.refresh(user)
        return attach_rbac(user, self.db), generated

    def require_assignable(self, user_id: int) -> User:
        """校验用户可作为工单受理人。"""
        user = self.get_by_id(user_id)
        if user is None:
            raise NotFoundError(f"受理人不存在: {user_id}")
        if user.status != UserStatus.ACTIVE:
            raise BusinessError("受理人账号已被禁用")
        roles = set(load_role_codes(self.db, user_id))
        if not roles & set(Roles.STAFF):
            raise BusinessError("受理人必须是管理员或客服人员")
        return user

    # ------------------------------------------------------------------ 内部
    def _resolve_roles(self, role_codes: list[str]) -> list[Role]:
        codes = list(dict.fromkeys(code.strip() for code in role_codes if code.strip()))
        if not codes:
            return []
        roles = list(
            self.db.execute(select(Role).where(Role.role_code.in_(codes))).scalars()
        )
        found = {role.role_code for role in roles}
        missing = [code for code in codes if code not in found]
        if missing:
            raise BusinessError(f"角色不存在: {', '.join(missing)}")
        return roles

    def _identity_exists(
        self, *, username: str | None = None, email: str | None = None
    ) -> bool:
        """判断用户名或邮箱是否已被占用。"""
        conditions = []
        if username:
            conditions.append(func.lower(User.username) == username.lower())
        if email:
            conditions.append(func.lower(User.email) == email.lower())
        if not conditions:
            return False
        stmt = select(User.id).where(or_(*conditions)).limit(1)
        return self.db.execute(stmt).scalar_one_or_none() is not None
