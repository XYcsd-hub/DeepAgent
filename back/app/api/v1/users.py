"""用户管理接口：基础身份与角色维护（管理员）。"""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.core.response import ApiResponse, PageData, ok, page_result
from app.dependencies import AdminUser, DbSession, Pagination
from app.schemas.common import MessageResponse
from app.schemas.user import (
    PasswordResetRequest,
    PasswordResetResponse,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["用户管理"])


@router.get(
    "",
    response_model=ApiResponse[PageData[UserOut]],
    summary="用户列表",
)
def list_users(
    db: DbSession,
    admin: AdminUser,
    pagination: Pagination,
    keyword: str | None = Query(None, description="用户名/邮箱/手机号关键字"),
    role_code: str | None = Query(None, alias="role", description="角色编码过滤"),
    status: int | None = Query(None, ge=0, le=1, description="1 启用 / 0 禁用"),
) -> dict:
    """分页查询用户列表。"""
    items, total = UserService(db).list_users(
        page=pagination.page,
        page_size=pagination.page_size,
        keyword=keyword,
        role_code=role_code,
        status=status,
    )
    return ok(
        page_result(
            [UserOut.from_user(item) for item in items],
            total,
            pagination.page,
            pagination.page_size,
        )
    )


@router.post(
    "",
    response_model=ApiResponse[UserOut],
    status_code=status.HTTP_201_CREATED,
    summary="创建用户",
)
def create_user(payload: UserCreate, db: DbSession, admin: AdminUser) -> dict:
    """管理员创建用户并分配角色。"""
    user = UserService(db).create_user(payload)
    return ok(UserOut.from_user(user))


@router.get("/{user_id}", response_model=ApiResponse[UserOut], summary="用户详情")
def get_user(user_id: int, db: DbSession, admin: AdminUser) -> dict:
    """按 ID 查询用户。"""
    user = UserService(db).get_user(user_id)
    return ok(UserOut.from_user(user))


@router.put("/{user_id}", response_model=ApiResponse[UserOut], summary="更新用户")
def update_user(
    user_id: int, payload: UserUpdate, db: DbSession, admin: AdminUser
) -> dict:
    """更新用户资料与角色。"""
    user = UserService(db).update_user(user_id, payload)
    return ok(UserOut.from_user(user))


@router.delete("/{user_id}", response_model=ApiResponse[MessageResponse], summary="删除用户")
def delete_user(user_id: int, db: DbSession, admin: AdminUser) -> dict:
    """删除用户（不能删除当前登录账号）。"""
    UserService(db).delete_user(user_id, operator_id=admin.id)
    return ok(MessageResponse(message="用户已删除"))


@router.post(
    "/{user_id}/reset-password",
    response_model=ApiResponse[PasswordResetResponse],
    summary="重置密码",
)
def reset_password(
    user_id: int,
    db: DbSession,
    admin: AdminUser,
    payload: PasswordResetRequest | None = None,
) -> dict:
    """重置用户密码；未提供新密码时自动生成并返回。"""
    _, generated = UserService(db).reset_password(
        user_id, payload.new_password if payload else None
    )
    return ok(
        PasswordResetResponse(
            message="密码已重置",
            new_password=generated,
        )
    )
