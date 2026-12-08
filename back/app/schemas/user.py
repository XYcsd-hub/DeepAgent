"""用户数据结构：创建、更新与输出模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.constants import UserStatus

UserType = Literal["staff", "customer"]


def _normalize_email(value: str) -> str:
    value = value.strip().lower()
    if "@" not in value or "." not in value.split("@")[-1]:
        raise ValueError("邮箱格式不正确")
    return value


class UserCreate(BaseModel):
    """创建用户请求。"""

    username: str = Field(..., min_length=3, max_length=50, description="登录用户名")
    email: str | None = Field(None, max_length=100, description="邮箱")
    password: str = Field(..., min_length=6, max_length=128, description="登录密码")
    phone: str | None = Field(None, max_length=20, description="手机号")
    avatar: str | None = Field(None, max_length=255, description="头像地址")
    user_type: UserType = Field("staff", description="用户类型：staff/customer")
    status: int = Field(UserStatus.ACTIVE, ge=0, le=1, description="1 启用 / 0 禁用")
    role_codes: list[str] = Field(
        ..., min_length=1, description="角色编码列表（至少一个）"
    )

    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str | None) -> str | None:
        return _normalize_email(value) if value else None


class UserUpdate(BaseModel):
    """更新用户请求（字段均可选）。"""

    email: str | None = Field(None, max_length=100)
    phone: str | None = Field(None, max_length=20)
    avatar: str | None = Field(None, max_length=255)
    user_type: UserType | None = None
    status: int | None = Field(None, ge=0, le=1)
    role_codes: list[str] | None = Field(
        None, min_length=1, description="角色编码列表（提供时至少一个）"
    )

    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str | None) -> str | None:
        return _normalize_email(value) if value else None


class SelfProfileUpdate(BaseModel):
    """当前用户自助更新资料：仅联系方式，不含角色、状态与密码。"""

    model_config = ConfigDict(extra="forbid")

    email: str | None = Field(None, max_length=100)
    phone: str | None = Field(None, max_length=20)
    avatar: str | None = Field(None, max_length=255)

    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str | None) -> str | None:
        return _normalize_email(value) if value else None

    @model_validator(mode="after")
    def _require_field(self) -> "SelfProfileUpdate":
        if not self.model_fields_set:
            raise ValueError("至少提供 email、phone、avatar 之一")
        return self


class UserOut(BaseModel):
    """用户输出模型（不包含密码散列）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str | None = None
    phone: str | None = None
    avatar: str | None = None
    user_type: str = "staff"
    status: int = UserStatus.ACTIVE
    last_login_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)

    # 兼容旧前端字段
    role: str | None = None
    is_active: bool = True
    full_name: str | None = None

    @classmethod
    def from_user(cls, user: Any) -> "UserOut":
        role_codes = list(getattr(user, "_role_codes", ()) or ())
        permission_codes = sorted(getattr(user, "_permission_codes", ()) or ())
        return cls(
            id=user.id,
            username=user.username,
            email=user.email,
            phone=user.phone,
            avatar=user.avatar,
            user_type=user.user_type,
            status=user.status,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
            updated_at=user.updated_at,
            roles=role_codes,
            permissions=permission_codes,
            role=role_codes[0] if role_codes else None,
            is_active=user.status == UserStatus.ACTIVE,
            full_name=getattr(user, "_display_name", None),
        )


class PasswordResetRequest(BaseModel):
    """管理员重置密码请求；不传则自动生成随机密码。"""

    new_password: str | None = Field(
        None, min_length=6, max_length=128, description="新密码，留空则自动生成"
    )


class PasswordResetResponse(BaseModel):
    """重置密码结果。"""

    message: str = "密码已重置"
    new_password: str | None = Field(None, description="自动生成的新密码（仅自动生成时返回）")
