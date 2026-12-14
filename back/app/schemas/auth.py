"""认证数据结构：注册、登录、令牌刷新与登出。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.user import UserOut


# 注册
class RegisterRequest(BaseModel):
    """注册请求。公开注册的角色会被强制为 customer。"""

    username: str = Field(..., min_length=3, max_length=50)
    email: str = Field(..., max_length=100)
    password: str = Field(..., min_length=6, max_length=128)
    phone: str | None = Field(None, max_length=20)
    role: str | None = Field(
        None, description="兼容字段：公开注册一律创建 customer 账号"
    )

    #告诉 Pydantic，这个方法用于校验 email 字段。
    @field_validator("email")
    #类方法装饰器 @classmethod
    @classmethod
    def _check_email(cls, value: str) -> str:
        """轻量邮箱格式校验。"""
        value = value.strip().lower()
        # 判断字符串中是否不包含 @
        # 判断邮箱中 @ 后面的部分是否不包含.
        if "@" not in value or "." not in value.split("@")[-1]:
            raise ValueError("邮箱格式不正确")
        return value


# 登录
class LoginRequest(BaseModel):
    """登录请求，支持用户名或邮箱登录。"""

    username: str = Field(..., min_length=1, max_length=128, description="用户名或邮箱")
    password: str = Field(..., min_length=1, max_length=128)


# 刷新令牌
class RefreshRequest(BaseModel):
    """刷新令牌请求。"""

    refresh_token: str = Field(..., min_length=10, description="刷新令牌")


# 令牌响应
class TokenResponse(BaseModel):
    """登录/注册成功后的令牌与用户信息。"""

    model_config = ConfigDict(from_attributes=True)

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut


# 登出响应
class LogoutResponse(BaseModel):
    """登出结果（无状态 JWT，仅返回提示）。"""

    message: str = "已退出登录"
