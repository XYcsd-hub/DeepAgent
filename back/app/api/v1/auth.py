"""认证接口模块：提供用户注册、登录、刷新令牌、登出与当前用户资料维护。

实现了三个核心功能：
1. 账号认证：公开注册（固定 customer 角色）、用户名/邮箱登录并签发访问与刷新令牌。
2. 令牌管理：使用 refresh token 换取新令牌对，登出时返回无状态提示。
3. 当前用户：查询当前登录用户信息，并允许自助更新联系方式。

接口分组：
1. 账号入口：POST /auth/register、POST /auth/login、POST /auth/logout
2. 令牌接口：POST /auth/refresh
3. 个人资料：GET /auth/me、PUT /auth/me

核心流程：
1. 账号注册与登录（register / login）
签发令牌
接收 RegisterRequest / LoginRequest，调用 AuthService.register / login 校验并返回 access/refresh token 与用户信息。

2. 令牌刷新（refresh）
换取新令牌对
解析 RefreshRequest 中的 refresh_token，调用 AuthService.refresh 校验后签发新的令牌对。

3. 登出（logout）
无状态退出
依赖 CurrentUser 校验登录态，调用 AuthService.logout 返回无状态登出提示，客户端丢弃本地令牌即可。

4. 当前用户资料（me / update_me）
查询与自助更新
me 直接由 CurrentUser 构建 UserOut；update_me 调用 UserService.update_self 仅更新联系方式并返回最新资料。
"""

from __future__ import annotations

from fastapi import APIRouter, status

from app.core.response import ApiResponse, ok
from app.dependencies import CurrentUser, DbSession
from app.schemas.auth import (
    LoginRequest,
    LogoutResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
)
from app.schemas.user import SelfProfileUpdate, UserOut
from app.services.auth_service import AuthService
from app.services.user_service import UserService

router = APIRouter(prefix="/auth", tags=["认证"])


# 注册接口：公开注册固定为 customer 角色
@router.post(
    "/register",
    response_model=ApiResponse[TokenResponse],
    status_code=status.HTTP_201_CREATED,
    summary="用户注册",
)
def register(payload: RegisterRequest, db: DbSession) -> dict:
    """注册新账号（公开注册固定为 customer 角色）并直接返回令牌。"""
    data = AuthService(db).register(payload)
    return ok(data)


# 登录接口：使用用户名或邮箱换取令牌
@router.post("/login", response_model=ApiResponse[TokenResponse], summary="用户登录")
def login(payload: LoginRequest, db: DbSession) -> dict:
    """使用用户名或邮箱登录，返回 access/refresh token 与用户信息。"""
    data = AuthService(db).login(payload)
    return ok(data)


# 刷新令牌接口：校验 refresh token 后签发新的令牌对
@router.post("/refresh", response_model=ApiResponse[TokenResponse], summary="刷新令牌")
def refresh(payload: RefreshRequest, db: DbSession) -> dict:
    """校验 refresh token 并签发新的令牌对。"""
    data = AuthService(db).refresh(payload.refresh_token)
    return ok(data)


# 登出接口：无状态 JWT 登出
@router.post("/logout", response_model=ApiResponse[LogoutResponse], summary="退出登录")
def logout(current_user: CurrentUser, db: DbSession) -> dict:
    """无状态 JWT 登出，客户端丢弃本地令牌即可。"""
    message = AuthService(db).logout()
    return ok(LogoutResponse(message=message))


# 获取当前登录用户信息接口
@router.get("/me", response_model=ApiResponse[UserOut], summary="当前登录用户")
def me(current_user: CurrentUser) -> dict:
    """返回当前 Bearer Token 对应的用户信息。"""
    return ok(UserOut.from_user(current_user))


# 更新当前登录用户资料接口（仅限联系方式）
@router.put("/me", response_model=ApiResponse[UserOut], summary="更新当前用户资料")
def update_me(
    payload: SelfProfileUpdate, current_user: CurrentUser, db: DbSession
) -> dict:
    """自助更新联系方式；角色、状态与密码不允许通过该接口修改。"""
    user = UserService(db).update_self(current_user.id, payload)
    return ok(UserOut.from_user(user))
