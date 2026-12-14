"""认证服务：注册、登录、JWT 签发与刷新。

用户角色来自 ``user_roles`` / ``roles``（RBAC），不再使用 users.role 列。
"""

from __future__ import annotations

from datetime import datetime, timezone

import jwt
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import Roles, UserStatus
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.database.postgres.models import Role, User, UserRole
from app.dependencies import attach_rbac, load_role_codes
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserOut


class AuthService:
    """账号认证服务。"""

    #这里的 db 是一个变量，表示传入的数据库会话对象。
    #Session：类型注解，表示 db 预期是一个 Session 对象
    # Session是SQLAlchemy
    # 提供的数据库会话对象类型。
    # 它主要负责：
    # - 执行数据库查询。
    # - 新增数据库记录。
    # - 修改数据库记录。
    # - 删除数据库记录。
    # - 管理数据库事务。
    def __init__(self, db: Session) -> None:
        """初始化认证服务。"""
        self.db = db

    # ------------------------------------------------------------------ 查询
    # identity 是用户名或邮箱。
    def _find_by_identity(self, identity: str) -> User | None:
        """按用户名或邮箱（不区分大小写）查询用户。"""
        value = identity.strip()
        stmt = (
            select(User)
            .where(
                or_(
                    # or_表示两个条件之间使用 OR（或者）。
                    # 只要其中一个条件成立，就符合查询要求。
                    func.lower(User.username) == value.lower(),
                    func.lower(User.email) == value.lower(),
                )
            )
            #限制最多查询一条用户记录
            .limit(1)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    # ------------------------------------------------------------------ 辅助
    # role_code 是角色编码（角色的唯一标识），用于区分系统中的不同用户角色。
    def _role(self, role_code: str) -> Role:
        role = self.db.execute(
            select(Role).where(Role.role_code == role_code)
        ).scalar_one_or_none()
        if role is None:
            raise ServiceUnavailableError(
                f"角色 {role_code!r} 未初始化，请先执行 scripts/init_db.py --seed"
            )
        return role

    # ------------------------------------------------------------------ 注册
    # payload 是注册请求数据，包含用户名、邮箱、密码和手机号。
    def register(self, payload: RegisterRequest) -> TokenResponse:
        """注册新账号。公开注册强制角色为 customer。"""
        username = payload.username.strip()
        email = payload.email.strip().lower()
        #谁真就返回谁
        existing = self._find_by_identity(username) or self._find_by_identity(email)
        if existing is not None:
            if existing.username.lower() == username.lower():
                raise ConflictError("用户名已被注册")
            raise ConflictError("邮箱已被注册")

        customer_role = self._role(Roles.CUSTOMER)
        user = User(
            username=username,
            email=email,
            password_hash=hash_password(payload.password),
            phone=(payload.phone or None),
            user_type="customer",
            status=UserStatus.ACTIVE,
            last_login_at=datetime.now(timezone.utc),
        )
        try:
            self.db.add(user)
            self.db.flush()
            self.db.add(UserRole(user_id=user.id, role_id=customer_role.id))
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("用户名或邮箱已被注册") from exc
        self.db.refresh(user)
        attach_rbac(user, self.db)
        return self._issue_tokens(user)

    # ------------------------------------------------------------------ 登录
    # payload 是登录请求数据，包含用户名和密码。
    def login(self, payload: LoginRequest) -> TokenResponse:
        """用户名/邮箱 + 密码登录，成功后更新最后登录时间。"""
        user = self._find_by_identity(payload.username)
        if user is None or not verify_password(payload.password, user.password_hash):
            raise UnauthorizedError("用户名或密码错误")
        if user.status != UserStatus.ACTIVE:
            raise ForbiddenError("账号已被禁用，请联系管理员")

        user.last_login_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(user)
        attach_rbac(user, self.db)
        return self._issue_tokens(user)

    # ------------------------------------------------------------------ 刷新
    # refresh_token 是刷新令牌。
    def refresh(self, refresh_token: str) -> TokenResponse:
        """校验 refresh token 并签发新的令牌对。"""
        try:
            payload = decode_token(refresh_token, expected_type="refresh")
        except jwt.ExpiredSignatureError as exc:
            raise UnauthorizedError("刷新令牌已过期，请重新登录") from exc
        except jwt.PyJWTError as exc:
            raise UnauthorizedError("无效的刷新令牌") from exc

        try:
            user_id = int(payload.get("sub", 0))
        except (TypeError, ValueError) as exc:
            raise UnauthorizedError("无效的刷新令牌") from exc
        user = self.db.get(User, user_id)
        if user is None:
            raise UnauthorizedError("用户不存在")
        if user.status != UserStatus.ACTIVE:
            raise ForbiddenError("账号已被禁用")
        attach_rbac(user, self.db)
        return self._issue_tokens(user)

    # ------------------------------------------------------------------ 登出
    # 无状态 JWT 登出，无需任何参数。
    def logout(self) -> str:
        """无状态 JWT 登出（客户端丢弃令牌即可）。"""
        return "已退出登录"

    # ------------------------------------------------------------------ 内部
    # user 是用户对象。
    def _issue_tokens(self, user: User) -> TokenResponse:
        """为用户签发 access/refresh token 并返回用户信息。"""
        role_codes = load_role_codes(self.db, user.id)
        return TokenResponse(
            access_token=create_access_token(
                user.id, role=role_codes[0] if role_codes else None
            ),
            refresh_token=create_refresh_token(user.id),
            token_type="bearer",
            user=UserOut.from_user(user),
        )
