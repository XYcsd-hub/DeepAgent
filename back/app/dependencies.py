"""全局依赖注入：数据库会话、当前用户、RBAC 校验、分页参数。

当前用户从 JWT 中解析用户 ID，再实时读取 ``user_roles`` /
``role_permissions``，因此角色或权限调整后立即生效，无需重新签发令牌。
"""

from __future__ import annotations

from typing import Annotated, Callable, Generator, Sequence

import jwt
from fastapi import Depends, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import MAX_PAGE_SIZE, Roles, UserStatus
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_token
from app.database.postgres.connection import get_session_factory
from app.database.postgres.models import Permission, Role, RolePermission, User, UserRole

bearer_scheme = HTTPBearer(auto_error=False, description="Bearer JWT")


def get_db() -> Generator[Session, None, None]:
    """请求级数据库会话：异常回滚，始终关闭。"""
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


DbSession = Annotated[Session, Depends(get_db)]


def load_role_codes(db: Session, user_id: int) -> list[str]:
    """读取用户角色编码（按角色 ID 稳定排序）。"""
    stmt = (
        select(Role.role_code)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
        .order_by(Role.id)
    )
    return list(db.execute(stmt).scalars().all())


def load_permission_codes(db: Session, user_id: int) -> list[str]:
    """读取用户通过角色获得的权限编码（去重）。"""
    stmt = (
        select(Permission.permission_code)
        .distinct()
        .join(
            RolePermission,
            RolePermission.permission_id == Permission.id,
        )
        .join(UserRole, UserRole.role_id == RolePermission.role_id)
        .where(UserRole.user_id == user_id)
    )
    return list(db.execute(stmt).scalars().all())


def attach_rbac(user: User, db: Session) -> User:
    """把角色与权限挂到用户实例上（不映射为数据库列）。"""
    role_codes = load_role_codes(db, user.id)
    permission_codes = load_permission_codes(db, user.id)
    user._role_codes = tuple(role_codes)  # type: ignore[attr-defined]
    user._permission_codes = frozenset(permission_codes)  # type: ignore[attr-defined]
    user.role = role_codes[0] if role_codes else None
    return user


def attach_rbac_bulk(users: Sequence[User], db: Session) -> Sequence[User]:
    """批量挂载角色与权限，避免列表接口逐用户查询（N+1）。

    固定使用两条查询：一条读取用户角色编码，一条读取角色对应权限编码。
    """
    if not users:
        return users

    user_ids = [user.id for user in users]
    role_stmt = (
        select(UserRole.user_id, Role.role_code)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id.in_(user_ids))
        .order_by(Role.id)
    )
    role_map: dict[int, list[str]] = {user_id: [] for user_id in user_ids}
    for user_id, role_code in db.execute(role_stmt):
        role_map[user_id].append(role_code)

    permission_stmt = (
        select(UserRole.user_id, Permission.permission_code)
        .distinct()
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(UserRole.user_id.in_(user_ids))
    )
    permission_map: dict[int, set[str]] = {user_id: set() for user_id in user_ids}
    for user_id, permission_code in db.execute(permission_stmt):
        permission_map[user_id].add(permission_code)

    for user in users:
        role_codes = role_map.get(user.id, [])
        user._role_codes = tuple(role_codes)  # type: ignore[attr-defined]
        user._permission_codes = frozenset(  # type: ignore[attr-defined]
            permission_map.get(user.id, set())
        )
        user.role = role_codes[0] if role_codes else None
    return users


def _resolve_user(token: str | None, db: Session) -> User:
    if not token:
        raise UnauthorizedError("缺少访问令牌")
    try:
        payload = decode_token(token, expected_type="access")
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("登录已过期，请重新登录") from exc
    except jwt.PyJWTError as exc:
        raise UnauthorizedError("无效的访问令牌") from exc
    user = db.get(User, int(payload.get("sub", 0)))
    if user is None:
        raise UnauthorizedError("用户不存在")
    if user.status != UserStatus.ACTIVE:
        raise ForbiddenError("账号已被禁用")
    return attach_rbac(user, db)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: DbSession,
) -> User:
    token = credentials.credentials if credentials else None
    return _resolve_user(token, db)


def get_optional_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: DbSession,
) -> User | None:
    if credentials is None:
        return None
    try:
        return _resolve_user(credentials.credentials, db)
    except (UnauthorizedError, ForbiddenError):
        return None


CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_optional_current_user)]


def user_roles(user: User) -> tuple[str, ...]:
    return tuple(getattr(user, "_role_codes", ()))


def user_permissions(user: User) -> frozenset[str]:
    return frozenset(getattr(user, "_permission_codes", ()))


def require_roles(*roles: str) -> Callable[[User], User]:
    """生成角色校验依赖：``Depends(require_roles(Roles.ADMIN))``。"""

    def _checker(user: CurrentUser) -> User:
        if not set(roles) & set(user_roles(user)):
            raise ForbiddenError(f"需要角色: {', '.join(roles)}")
        return user

    return _checker


def require_permissions(*permissions: str, require_all: bool = False) -> Callable[[User], User]:
    """生成权限校验依赖；管理员默认放行。

    ``require_all=False`` 表示拥有任意一个权限即可。
    """

    def _checker(user: CurrentUser) -> User:
        granted = user_permissions(user)
        if Roles.ADMIN in user_roles(user):
            return user
        if require_all:
            allowed = all(permission in granted for permission in permissions)
        else:
            allowed = any(permission in granted for permission in permissions)
        if not allowed:
            raise ForbiddenError(f"缺少权限: {', '.join(permissions)}")
        return user

    return _checker


AdminUser = Annotated[User, Depends(require_roles(Roles.ADMIN))]
StaffUser = Annotated[User, Depends(require_roles(*Roles.STAFF))]


class PaginationParams:
    def __init__(
        self,
        page: int = Query(1, ge=1, description="页码"),
        page_size: int = Query(10, ge=1, le=MAX_PAGE_SIZE, description="每页数量"),
    ) -> None:
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


Pagination = Annotated[PaginationParams, Depends(PaginationParams)]
