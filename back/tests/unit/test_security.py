"""密码哈希与 JWT 单元测试。

核心流程：
1. 密码哈希（test_password_hash_roundtrip / test_verify_malformed_hash）
验证 PBKDF2 哈希与校验
调用 hash_password 断言格式前缀与明文不同，verify_password 正确密码通过、错误密码与畸形哈希返回 False。

2. 访问令牌（test_access_token_roundtrip）
验证 JWT 签发与解析
调用 create_access_token 生成令牌并用 decode_token 校验 type=access，断言 sub、type 与 role 载荷。

3. 令牌类型与篡改校验（test_refresh_token_type_mismatch / test_tampered_token_rejected）
验证非法令牌拒绝
使用 refresh 令牌按 access 解析断言抛出 InvalidTokenError，篡改令牌断言抛出 PyJWTError。
"""

from __future__ import annotations

import pytest
import jwt

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)


def test_password_hash_roundtrip() -> None:
    hashed = hash_password("S3cret-pass")
    assert hashed != "S3cret-pass"
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password("S3cret-pass", hashed)
    assert not verify_password("wrong-pass", hashed)


def test_verify_malformed_hash() -> None:
    assert not verify_password("x", "not-a-valid-hash")


def test_access_token_roundtrip() -> None:
    token = create_access_token(42, role="agent")
    payload = decode_token(token, expected_type="access")
    assert payload["sub"] == "42"
    assert payload["type"] == "access"
    assert payload["role"] == "agent"


def test_refresh_token_type_mismatch() -> None:
    token = create_refresh_token(42)
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(token, expected_type="access")


def test_tampered_token_rejected() -> None:
    token = create_access_token(1)
    with pytest.raises(jwt.PyJWTError):
        decode_token(token + "tampered")
