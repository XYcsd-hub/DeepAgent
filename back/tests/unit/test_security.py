"""密码哈希与 JWT 单元测试。"""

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
