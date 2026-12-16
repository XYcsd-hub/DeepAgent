"""全局依赖注入模块：提供数据库会话、当前用户、RBAC 角色/权限校验与分页参数。

实现了五个核心功能：
1. 数据库会话管理：为每个请求创建独立的 SQLAlchemy 会话，异常回滚、结束关闭。
2. 用户身份解析：从 Bearer Token 解析用户 ID，实时加载用户角色与权限。
3. RBAC 校验工厂：按角色或权限生成 FastAPI 依赖，支持任意/全部权限与管理员放行。
4. 批量权限挂载：列表接口一次性查询多用户角色与权限，避免 N+1 查询。
5. 分页参数解析：统一校验页码与每页数量，并计算查询偏移量。

当前用户从 JWT 中解析用户 ID，再实时读取 ``user_roles`` /
``role_permissions``，因此角色或权限调整后立即生效，无需重新签发令牌。

核心流程：
1. 数据库会话依赖（get_db）
管理请求级会话
通过 get_session_factory 创建 Session 并 yield 给路由，异常时回滚，finally 始终关闭会话。

2. 身份解析（_resolve_user / get_current_user / get_optional_current_user）
从令牌获取当前用户
读取 Bearer 令牌并调用 decode_token(expected_type="access") 解析用户 ID，查询用户、校验启用状态，再调用 attach_rbac 挂载角色与权限；必需认证抛出 UnauthorizedError/ForbiddenError，可选版本失败返回 None。

3. 角色与权限加载（load_role_codes / load_permission_codes / attach_rbac / attach_rbac_bulk）
挂载用户 RBAC 信息
单用户直接查询角色编码与去重权限编码挂到实例属性 _role_codes/_permission_codes；列表场景使用 attach_rbac_bulk 以两条批量查询避免 N+1。

4. 权限校验依赖工厂（require_roles / require_permissions / AdminUser / StaffUser）
生成路由鉴权依赖
require_roles 按角色交集校验；require_permissions 对管理员放行，并按 require_all 判断全部或任意权限，未通过抛出 ForbiddenError。

5. 分页参数解析（PaginationParams）
解析页码与偏移量
通过 Query 校验 page>=1、page_size<=MAX_PAGE_SIZE，offset 属性计算 (page-1)*page_size。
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

# HTTP Bearer 凭证解析器：auto_error=False 表示缺少令牌时交给后续依赖自行抛出业务异常
bearer_scheme = HTTPBearer(auto_error=False, description="Bearer JWT")


# 获取请求级数据库会话
def get_db() -> Generator[Session, None, None]:
    """请求级数据库会话：异常回滚，始终关闭。"""
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        # 业务处理异常时回滚事务
        session.rollback()
        raise
    finally:
        # 无论成功失败都关闭会话，归还连接
        session.close()


# 数据库会话类型别名：可直接作为路由参数类型声明使用
DbSession = Annotated[Session, Depends(get_db)]


# 读取用户角色编码列表
def load_role_codes(db: Session, user_id: int) -> list[str]:
    """读取用户角色编码（按角色 ID 稳定排序）。"""
    stmt = (
        select(Role.role_code)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
        .order_by(Role.id)
    )
    return list(db.execute(stmt).scalars().all())


# 读取用户权限编码列表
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


# 为单个用户挂载角色与权限信息
def attach_rbac(user: User, db: Session) -> User:
    """把角色与权限挂到用户实例上（不映射为数据库列）。"""
    role_codes = load_role_codes(db, user.id)
    permission_codes = load_permission_codes(db, user.id)
    # 以下属性仅在内存中临时挂载，不会持久化到数据库
    user._role_codes = tuple(role_codes)  # type: ignore[attr-defined]
    user._permission_codes = frozenset(permission_codes)  # type: ignore[attr-defined]
    user.role = role_codes[0] if role_codes else None
    return user


# 批量为用户列表挂载角色与权限
def attach_rbac_bulk(users: Sequence[User], db: Session) -> Sequence[User]:
    """批量挂载角色与权限，避免列表接口逐用户查询（N+1）。

    固定使用两条查询：一条读取用户角色编码，一条读取角色对应权限编码。
    """
    if not users:
        return users

    user_ids = [user.id for user in users]
    # 第一条查询：批量读取所有用户的角色编码
    role_stmt = (
        select(UserRole.user_id, Role.role_code)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id.in_(user_ids))
        .order_by(Role.id)
    )
    role_map: dict[int, list[str]] = {user_id: [] for user_id in user_ids}
    for user_id, role_code in db.execute(role_stmt):
        role_map[user_id].append(role_code)

    # 第二条查询：批量读取所有用户通过角色获得的权限编码（去重）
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

    # 将查询结果挂载回每个用户实例
    for user in users:
        role_codes = role_map.get(user.id, [])
        user._role_codes = tuple(role_codes)  # type: ignore[attr-defined]
        user._permission_codes = frozenset(  # type: ignore[attr-defined]
            permission_map.get(user.id, set())
        )
        user.role = role_codes[0] if role_codes else None
    return users


# 解析访问令牌并获取对应用户
def _resolve_user(token: str | None, db: Session) -> User:
    if not token:
        raise UnauthorizedError("缺少访问令牌")
    try:
        payload = decode_token(token, expected_type="access")
    except jwt.ExpiredSignatureError as exc:
        # Token 已过期
        raise UnauthorizedError("登录已过期，请重新登录") from exc
    except jwt.PyJWTError as exc:
        # Token 非法或签名校验失败
        raise UnauthorizedError("无效的访问令牌") from exc
    user = db.get(User, int(payload.get("sub", 0)))
    if user is None:
        raise UnauthorizedError("用户不存在")
    if user.status != UserStatus.ACTIVE:
        raise ForbiddenError("账号已被禁用")
    return attach_rbac(user, db)


# 获取当前登录用户（必须认证）
def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: DbSession,
) -> User:
    token = credentials.credentials if credentials else None
    return _resolve_user(token, db)


# 获取可选当前用户：未携带或无效令牌时返回 None，不抛异常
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


# 依赖类型别名：路由参数可直接声明为 CurrentUser / OptionalUser
CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_optional_current_user)]


# 读取用户角色编码元组
def user_roles(user: User) -> tuple[str, ...]:
    return tuple(getattr(user, "_role_codes", ()))


# 读取用户权限编码集合
def user_permissions(user: User) -> frozenset[str]:
    return frozenset(getattr(user, "_permission_codes", ()))


# 角色校验依赖工厂
def require_roles(*roles: str) -> Callable[[User], User]:
    """生成角色校验依赖：``Depends(require_roles(Roles.ADMIN))``。"""

    # 校验函数：命中任意一个角色即放行
    def _checker(user: CurrentUser) -> User:
        if not set(roles) & set(user_roles(user)):
            raise ForbiddenError(f"需要角色: {', '.join(roles)}")
        return user

    return _checker


# 权限校验依赖工厂
def require_permissions(*permissions: str, require_all: bool = False) -> Callable[[User], User]:
    """生成权限校验依赖；管理员默认放行。

    ``require_all=False`` 表示拥有任意一个权限即可。
    """

    # 校验函数：管理员直接放行，其余按任意/全部权限判断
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


# 常用角色依赖别名：管理员与员工（admin/supervisor/agent/ticket_handler）
AdminUser = Annotated[User, Depends(require_roles(Roles.ADMIN))]
StaffUser = Annotated[User, Depends(require_roles(*Roles.STAFF))]


# 分页参数依赖类
class PaginationParams:
    # 从查询参数解析 page 与 page_size，并校验取值范围
    def __init__(
        self,
        page: int = Query(1, ge=1, description="页码"),
        page_size: int = Query(10, ge=1, le=MAX_PAGE_SIZE, description="每页数量"),
    ) -> None:
        self.page = page
        self.page_size = page_size

    # 计算数据库查询偏移量 offset
    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


# 分页依赖类型别名
Pagination = Annotated[PaginationParams, Depends(PaginationParams)]
