"""日志脱敏单元测试。"""

from __future__ import annotations

from app.core.logging import redact_text


def test_redact_key_value() -> None:
    text = "login password=SuperSecret token: abcdef authorization=BearerValue"
    redacted = redact_text(text)
    assert "SuperSecret" not in redacted
    assert "abcdef" not in redacted
    assert "BearerValue" not in redacted
    assert "password=***" in redacted


def test_redact_bearer_and_jwt() -> None:
    text = "Authorization: Bearer abc.def.ghi eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signature"
    redacted = redact_text(text)
    assert "abc.def.ghi" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "***" in redacted


def test_redact_quoted_json() -> None:
    text = '{"username": "admin", "password": "SuperSecret", "token": "abc"}'
    redacted = redact_text(text)
    assert "SuperSecret" not in redacted
    assert '"password": "***"' in redacted
    assert '"token": "***"' in redacted
    assert "admin" in redacted


def test_redact_database_url() -> None:
    text = "connect postgresql://postgres:my-password@localhost:5432/db"
    redacted = redact_text(text)
    assert "my-password" not in redacted
    assert "postgresql://postgres:***@localhost" in redacted


def test_redact_keeps_normal_text() -> None:
    assert redact_text("订单查询成功") == "订单查询成功"
