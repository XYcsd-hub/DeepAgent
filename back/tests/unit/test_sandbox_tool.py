"""python_execute 工具单元测试（不启动真实容器）。

核心流程：
1. 工具注册元数据（test_tool_registration_metadata）
验证工具规格
读取 python_execute.__tool_spec__，断言名称、permission=sandbox:execute、risk_level=critical、需要审批且参数含 code。

2. 成功执行（test_success_returns_standard_tool_result）
验证标准结果封装
monkeypatch sandbox_manager.execute 返回成功 SandboxResult，调用异步工具断言 tool、success、error 与 data 中的 stdout/exit_code。

3. 非零退出（test_non_zero_exit_is_failure_with_data）
验证失败保留输出数据
模拟 exit_code=1 且 stderr 有内容的结果，断言 success=False 且 data 保留退出码与 stderr，error 包含 exit_code=1。

4. 基础设施错误与参数透传（test_infrastructure_error_has_no_data / test_timeout_parameter_is_forwarded）
验证错误无数据与超时转发
断言 infrastructure_error 时 data=None 并返回错误消息，另记录调用参数验证 code 与 timeout_seconds 被原样传入 manager。
"""

from __future__ import annotations

import asyncio

import pytest

from app.harness.sandbox.sandbox_result import SandboxResult
from app.tools.sandbox import python_execute as tool_module
from app.tools.sandbox.python_execute import python_execute


def _run(code: str, timeout_seconds: int | None = None) -> dict:
    return asyncio.run(python_execute(code=code, timeout_seconds=timeout_seconds))


def test_tool_registration_metadata() -> None:
    spec = getattr(python_execute, "__tool_spec__", None)
    assert spec is not None
    assert spec.name == "python_execute"
    assert spec.permission == "sandbox:execute"
    assert spec.risk_level == "critical"
    assert spec.requires_approval is True
    assert "code" in spec.parameters["properties"]


def test_success_returns_standard_tool_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        tool_module.sandbox_manager,
        "execute",
        lambda code, timeout_seconds=None: SandboxResult(
            success=True,
            stdout="42\n",
            stderr="",
            exit_code=0,
            duration_ms=8.0,
            image="python:3.12.16-bookworm",
        ),
    )

    result = _run("print(42)")

    assert result["tool"] == "python_execute"
    assert result["success"] is True
    assert result["error"] is None
    assert result["data"]["stdout"] == "42\n"
    assert result["data"]["exit_code"] == 0


def test_non_zero_exit_is_failure_with_data(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        tool_module.sandbox_manager,
        "execute",
        lambda code, timeout_seconds=None: SandboxResult(
            success=False,
            stdout="",
            stderr="boom\n",
            exit_code=1,
            error="Python 执行失败（exit_code=1）",
            duration_ms=5.0,
        ),
    )

    result = _run("raise SystemExit(1)")

    assert result["success"] is False
    assert result["data"]["exit_code"] == 1
    assert result["data"]["stderr"] == "boom\n"
    assert "exit_code=1" in result["error"]


def test_infrastructure_error_has_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        tool_module.sandbox_manager,
        "execute",
        lambda code, timeout_seconds=None: SandboxResult.infrastructure_error(
            "SANDBOX_UNAVAILABLE", "沙箱不可用: Docker 未就绪"
        ),
    )

    result = _run("print(1)")

    assert result["success"] is False
    assert result["data"] is None
    assert result["error"] == "沙箱不可用: Docker 未就绪"


def test_timeout_parameter_is_forwarded(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict = {}

    def fake_execute(code: str, timeout_seconds: int | None = None) -> SandboxResult:
        captured["code"] = code
        captured["timeout_seconds"] = timeout_seconds
        return SandboxResult(success=True, exit_code=0)

    monkeypatch.setattr(tool_module.sandbox_manager, "execute", fake_execute)

    _run("print(1)", timeout_seconds=7)

    assert captured == {"code": "print(1)", "timeout_seconds": 7}
