"""用户数据结构：创建、更新与输出模型。

定义用户创建/更新、自助资料更新、用户输出、密码重置请求与响应等模型。

核心流程：
1. 用户创建与更新（UserCreate / UserUpdate）
接收用户写入参数
UserCreate 要求 username 3~50、password 6~128、role_codes 至少一个；UserUpdate 字段全部可选；两者的 _check_email 均调用 _normalize_email 去除空格、转小写并校验邮箱格式。

2. 自助资料更新（SelfProfileUpdate）
限制可修改字段
仅开放 email、phone、avatar，禁止额外字段（extra="forbid"）；模型校验器 _require_field 要求至少显式提供一个字段，邮箱复用 _normalize_email 校验。

3. 用户输出与构造（UserOut / UserOut.from_user）
序列化用户信息
开启 from_attributes，输出基本资料、roles、permissions 及兼容旧前端的 role、is_active、full_name；from_user 类方法从 ORM 对象提取 _role_codes、_permission_codes 与 _display_name 构造输出。

4. 密码重置模型（PasswordResetRequest / PasswordResetResponse）
承载管理员重置密码
请求可指定 new_password（6~128 字符），留空时由系统自动生成；响应返回提示 message 与自动生成时的新密码 new_password。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.constants import UserStatus

# 用户类型枚举：员工 / 客户
UserType = Literal["staff", "customer"]


# 邮箱规范化与轻量格式校验
def _normalize_email(value: str) -> str:
    value = value.strip().lower()
    if "@" not in value or "." not in value.split("@")[-1]:
        raise ValueError("邮箱格式不正确")
    return value


# 创建用户请求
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


# 更新用户请求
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


# 当前用户自助更新资料
class SelfProfileUpdate(BaseModel):
    """当前用户自助更新资料：仅联系方式，不含角色、状态与密码。"""

    # 禁止额外字段，避免越权修改角色/状态等
    model_config = ConfigDict(extra="forbid")

    email: str | None = Field(None, max_length=100)
    phone: str | None = Field(None, max_length=20)
    avatar: str | None = Field(None, max_length=255)

    # 邮箱规范化与格式校验
    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str | None) -> str | None:
        return _normalize_email(value) if value else None

    # 模型校验：至少有一个字段被显式提供
    @model_validator(mode="after")
    def _require_field(self) -> "SelfProfileUpdate":
        if not self.model_fields_set:
            raise ValueError("至少提供 email、phone、avatar 之一")
        return self


# 用户输出
class UserOut(BaseModel):
    """用户输出模型（不包含密码散列）。"""

    # 支持从 ORM 对象读取属性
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
    # 角色编码列表与权限编码列表
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)

    # 兼容旧前端字段
    role: str | None = None
    is_active: bool = True
    full_name: str | None = None

    # 由用户 ORM 对象构造输出模型，兼容旧前端字段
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


# 管理员重置密码请求
class PasswordResetRequest(BaseModel):
    """管理员重置密码请求；不传则自动生成随机密码。"""

    new_password: str | None = Field(
        None, min_length=6, max_length=128, description="新密码，留空则自动生成"
    )


# 重置密码结果
class PasswordResetResponse(BaseModel):
    """重置密码结果。"""

    message: str = "密码已重置"
    new_password: str | None = Field(None, description="自动生成的新密码（仅自动生成时返回）")
