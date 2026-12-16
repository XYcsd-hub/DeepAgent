"""认证数据结构：注册、登录、令牌刷新与登出。

定义认证接口的请求模型（注册、登录、刷新令牌）与响应模型（令牌、登出结果）。

核心流程：
1. 注册请求与邮箱校验（RegisterRequest）
接收注册信息
约束 username 3~50、password 6~128、email 最长 100；由 _check_email 去除空格并转小写，校验 @ 与域名中的点号，公开注册角色固定为 customer。

2. 登录与刷新令牌请求（LoginRequest / RefreshRequest）
接收认证凭据
LoginRequest 支持用户名或邮箱登录，username 与 password 长度 1~128；RefreshRequest 要求 refresh_token 至少 10 个字符。

3. 令牌响应模型（TokenResponse）
返回登录/注册结果
包含 access_token、refresh_token、固定为 bearer 的 token_type，以及用户信息 user（UserOut），并支持从 ORM 对象读取属性。

4. 登出响应（LogoutResponse）
返回登出提示
定义默认 message 为“已退出登录”，用于无状态 JWT 登出接口的响应体。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.user import UserOut


# 注册
class RegisterRequest(BaseModel):
    """注册请求。公开注册的角色会被强制为 customer。"""

    # 登录用户名，长度限制 3~50
    username: str = Field(..., min_length=3, max_length=50)
    # 邮箱，提交后会经过下方校验器规范化
    email: str = Field(..., max_length=100)
    # 登录密码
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

    # 支持从 ORM 对象读取属性
    model_config = ConfigDict(from_attributes=True)

    # 访问令牌与刷新令牌
    access_token: str
    refresh_token: str
    # 令牌类型，固定为 bearer
    token_type: str = "bearer"
    user: UserOut


# 登出响应
class LogoutResponse(BaseModel):
    """登出结果（无状态 JWT，仅返回提示）。"""

    message: str = "已退出登录"
