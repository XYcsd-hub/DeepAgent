"""认证接口：注册、登录、刷新令牌、登出与当前用户。"""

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


# 注册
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


#登录
@router.post("/login", response_model=ApiResponse[TokenResponse], summary="用户登录")
def login(payload: LoginRequest, db: DbSession) -> dict:
    """使用用户名或邮箱登录，返回 access/refresh token 与用户信息。"""
    data = AuthService(db).login(payload)
    return ok(data)


# 刷新令牌
@router.post("/refresh", response_model=ApiResponse[TokenResponse], summary="刷新令牌")
def refresh(payload: RefreshRequest, db: DbSession) -> dict:
    """校验 refresh token 并签发新的令牌对。"""
    data = AuthService(db).refresh(payload.refresh_token)
    return ok(data)


# 登出
@router.post("/logout", response_model=ApiResponse[LogoutResponse], summary="退出登录")
def logout(current_user: CurrentUser, db: DbSession) -> dict:
    """无状态 JWT 登出，客户端丢弃本地令牌即可。"""
    message = AuthService(db).logout()
    return ok(LogoutResponse(message=message))


# 当前用户
@router.get("/me", response_model=ApiResponse[UserOut], summary="当前登录用户")
def me(current_user: CurrentUser) -> dict:
    """返回当前 Bearer Token 对应的用户信息。"""
    return ok(UserOut.from_user(current_user))


# 更新当前用户资料
@router.put("/me", response_model=ApiResponse[UserOut], summary="更新当前用户资料")
def update_me(
    payload: SelfProfileUpdate, current_user: CurrentUser, db: DbSession
) -> dict:
    """自助更新联系方式；角色、状态与密码不允许通过该接口修改。"""
    user = UserService(db).update_self(current_user.id, payload)
    return ok(UserOut.from_user(user))
