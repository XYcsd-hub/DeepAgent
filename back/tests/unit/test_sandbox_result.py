"""沙箱结果对象与输出截断单元测试。"""

from __future__ import annotations

from app.harness.sandbox.sandbox_result import SandboxResult, truncate_output


def test_truncate_output_keeps_short_text() -> None:
    text, truncated = truncate_output(b"hello", limit=10)
    assert text == "hello"
    assert truncated is False


def test_truncate_output_cuts_ascii_and_marks() -> None:
    text, truncated = truncate_output(b"a" * 10, limit=5)
    assert text == "aaaaa"
    assert truncated is True


def test_truncate_output_handles_multibyte_without_crash() -> None:
    text, truncated = truncate_output("中文内容", limit=4)
    assert truncated is True
    assert text.startswith("中")
    assert len(text.encode("utf-8")) <= 4


def test_truncate_output_decodes_invalid_bytes() -> None:
    text, truncated = truncate_output(b"\xff\xfeok", limit=10)
    assert "ok" in text
    assert truncated is False


def test_result_to_dict_contains_standard_fields() -> None:
    result = SandboxResult(
        success=True,
        stdout="42\n",
        stderr="",
        exit_code=0,
        timed_out=False,
        duration_ms=12.5,
        truncated=False,
        image="python:3.12.16-bookworm",
    )
    data = result.to_dict()
    assert data["success"] is True
    assert data["stdout"] == "42\n"
    assert data["stderr"] == ""
    assert data["exit_code"] == 0
    assert data["timed_out"] is False
    assert data["truncated"] is False
    assert data["duration_ms"] == 12.5
    assert data["image"] == "python:3.12.16-bookworm"
    assert "error_code" in data


def test_infrastructure_error_result_has_code_and_message() -> None:
    result = SandboxResult.infrastructure_error(
        "SANDBOX_DISABLED", "沙箱未启用", duration_ms=1.0
    )
    assert result.success is False
    assert result.error_code == "SANDBOX_DISABLED"
    assert result.error == "沙箱未启用"
    assert result.to_dict()["error"] == "沙箱未启用"
