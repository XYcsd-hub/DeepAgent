"""
JWT 身份认证与密码安全模块，主要负责两件事：
1. 密码安全：用户注册时对密码进行加密散列，登录时验证密码是否正确。
2. JWT 身份认证：登录成功后生成 Token，后续请求通过 Token 验证用户身份。

核心流程：
1. 密码散列（hash_password）
生成加盐哈希
使用 16 字节随机盐与 PBKDF2-HMAC-SHA256（260000 次迭代）计算摘要，按 algorithm$iterations$salt$digest 的 Base64 格式拼接存储。

2. 密码校验（verify_password）
比对明文与哈希
解析存储格式并重算 PBKDF2 摘要，使用 hmac.compare_digest 恒定时间比较，格式错误返回 False。

3. JWT 生成（_create_token / create_access_token / create_refresh_token）
签发访问与刷新令牌
_create_token 写入 sub、type、iat、exp 并用 settings.secret_key 与 settings.algorithm 编码；create_access_token 附带可选 role 与额外声明，create_refresh_token 签发刷新令牌。

4. JWT 解析（decode_token）
校验令牌合法性
使用 jwt.decode 验证签名和过期时间，可选 expected_type 校验 token 类型，失败时抛出 jwt.PyJWTError。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from app.core.config import settings

_ALGORITHM = "pbkdf2_sha256"
_ITERATIONS = 260_000

# 密码安全
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITERATIONS)
    return "$".join(
        [
            _ALGORITHM,
            str(_ITERATIONS),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        ]
    )

# 密码验证
def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        algorithm, iterations, salt_b64, digest_b64 = hashed_password.split("$")
        if algorithm != _ALGORITHM:
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac(
            "sha256", plain_password.encode("utf-8"), salt, int(iterations)
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

# JWT 工具
def _create_token(
    subject: str | int,
    token_type: str,
    expires_delta: timedelta,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)

# 创建访问令牌
def create_access_token(
    subject: str | int,
    role: str | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    claims = dict(extra_claims or {})
    if role:
        claims["role"] = role
    return _create_token(
        subject,
        "access",
        timedelta(minutes=settings.access_token_expire_minutes),
        claims,
    )

# 创建刷新令牌
def create_refresh_token(subject: str | int) -> str:
    return _create_token(
        subject, "refresh", timedelta(days=settings.refresh_token_expire_days)
    )

# 解码 JWT
def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any]:
    """解析并校验 JWT，失败时抛出 ``jwt.PyJWTError``。"""
    payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
    if expected_type and payload.get("type") != expected_type:
        raise jwt.InvalidTokenError("token 类型不匹配")
    return payload
