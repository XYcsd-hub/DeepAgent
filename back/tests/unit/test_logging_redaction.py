"""日志脱敏单元测试。

核心流程：
1. 键值对脱敏（test_redact_key_value）
验证等号与冒号敏感字段
输入含 password=、token: 与 authorization= 的文本，断言敏感值被替换且保留 password=***。

2. Bearer 与 JWT 脱敏（test_redact_bearer_and_jwt）
验证认证串与令牌隐藏
输入 Authorization Bearer 与 JWT 文本，断言令牌片段均被星号替换。

3. JSON 与数据库 URL 脱敏（test_redact_quoted_json / test_redact_database_url）
验证引号字段与连接串
断言 JSON 中 password/token 值被替换且保留 username，数据库 URL 密码被替换为 ***。

4. 普通文本保留（test_redact_keeps_normal_text）
验证无敏感内容不变
断言中文普通文本经 redact_text 后保持不变。
"""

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
