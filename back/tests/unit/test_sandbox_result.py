"""沙箱结果对象与输出截断单元测试。

核心流程：
1. 短文本截断（test_truncate_output_keeps_short_text）
验证不超限原样返回
调用 truncate_output 处理 b"hello" 与 limit=10，断言文本为 hello 且 truncated=False。

2. ASCII 与多字节截断（test_truncate_output_cuts_ascii_and_marks / test_truncate_output_handles_multibyte_without_crash）
验证按字节裁剪与 UTF-8 安全
断言超长 ASCII 被裁到 limit 并标记 truncated，中文内容在字节限制内尽量保留有效字符且不崩溃。

3. 非法字节解码（test_truncate_output_decodes_invalid_bytes）
验证容错解码
传入含无效字节 b"\xff\xfeok" 的输入，断言结果包含 ok 且未截断。

4. 结果序列化与错误工厂（test_result_to_dict_contains_standard_fields / test_infrastructure_error_result_has_code_and_message）
验证标准字段与基础设施错误
断言 to_dict 包含 success/stdout/stderr/exit_code/timed_out/truncated/duration_ms/image/error_code，并验证 infrastructure_error 设置 success=False 与错误码消息。
"""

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
