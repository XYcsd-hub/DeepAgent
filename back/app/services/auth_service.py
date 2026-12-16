"""认证服务：注册、登录、JWT 签发与刷新。

核心业务流程：
1. 注册：校验用户名/邮箱唯一性，创建 customer 角色账号并绑定客户档案。
2. 登录：校验用户名/邮箱与密码，检查账号状态后签发令牌对。
3. 刷新：校验 refresh token，重新查询用户并签发新令牌对。
4. 登出：无状态 JWT 登出，客户端丢弃令牌即可。

用户角色来自 ``user_roles`` / ``roles``（RBAC），不再使用 users.role 列。

核心流程：
1. 身份查询（AuthService._find_by_identity）
定位账号
按用户名或邮箱（忽略大小写）查询用户，供注册去重与登录校验共用。

2. 注册开户（AuthService.register）
创建客户账号
校验用户名/邮箱唯一性，强制绑定 customer 角色，同步创建客户档案后签发令牌对。

3. 登录校验（AuthService.login）
验证凭据
校验用户名/邮箱与密码，检查账号为启用状态后更新最后登录时间并签发令牌对。

4. 令牌刷新（AuthService.refresh）
续签令牌
校验 refresh token 类型与有效期，重新查询用户并确认账号状态后签发新令牌对。

5. 令牌签发（AuthService._issue_tokens / logout）
返回认证结果
读取用户角色编码并生成 access/refresh token 与用户信息；登出为无状态操作，直接返回提示。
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


# 账号认证服务，处理注册、登录与令牌生命周期
class AuthService:
    """账号认证服务。"""

    #初始化认证服务，保存数据库会话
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
    # identity 是用户名或邮箱，按用户名或邮箱（忽略大小写）查询用户。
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
        # 角色为种子数据，缺失通常说明数据库尚未初始化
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
        # 用户名去空格、邮箱统一转小写，便于后续唯一性比较
        username = payload.username.strip()
        email = payload.email.strip().lower()
        #谁真就返回谁
        existing = self._find_by_identity(username) or self._find_by_identity(email)
        if existing is not None:
            # 区分是用户名冲突还是邮箱冲突，返回更明确的提示
            if existing.username.lower() == username.lower():
                raise ConflictError("用户名已被注册")
            raise ConflictError("邮箱已被注册")

        # 公开注册强制绑定 customer 角色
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
            # 公开注册的客户账号同步创建并绑定客户档案，保证数据归属校验可通过
            from app.services.customer_service import CustomerService

            CustomerService(self.db).ensure_account_profile(user)
            self.db.commit()
        except IntegrityError as exc:
            # 并发注册导致唯一约束冲突时回滚并转换为业务异常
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
        # 用户不存在与密码错误返回同一提示，避免账号枚举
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
            # 只接受 type=refresh 的令牌，防止用访问令牌刷新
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
