"""工作区相关工具单元测试。

核心流程：
1. 工具元数据检查（test_tool_metadata）
验证四个工作区工具规格
读取 python_workspace_exec、sandbox_file_write/read/list 的 __tool_spec__，断言名称、权限、风险等级与参数定义。

2. 工作区代码执行（test_workspace_exec_forwards_path_and_image / test_workspace_exec_invalid_session / test_workspace_exec_non_zero_exit_keeps_data）
验证执行工具转发与错误处理
monkeypatch 假管理器与 ensure，断言路径与镜像透传、非法 session 返回 INVALID_SESSION_ID、非零退出保留 data 中的退出码与 stderr。

3. 文件写入工具（test_file_write_success / test_file_write_error）
验证写入封装
注入 FakeWorkspaceManager，断言成功返回大小并记录调用参数，WorkspaceError 被捕获为 success=False 且错误含错误码。

4. 文件读取与列表工具（test_file_read_success / test_file_read_error / test_file_list_success）
验证读取与列目录封装
断言读取成功返回 content，读取异常包含 FILE_NOT_FOUND，列表工具透传 recursive 并返回 count 与调用记录。
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app.harness.sandbox.sandbox_config import SandboxConfig
from app.harness.sandbox.sandbox_result import SandboxResult
from app.harness.sandbox.workspace_manager import WorkspaceError
from app.tools.sandbox import python_workspace_exec as exec_module
from app.tools.sandbox import sandbox_file_list as list_module
from app.tools.sandbox import sandbox_file_read as read_module
from app.tools.sandbox import sandbox_file_write as write_module
from app.tools.sandbox.python_workspace_exec import python_workspace_exec
from app.tools.sandbox.sandbox_file_list import sandbox_file_list
from app.tools.sandbox.sandbox_file_read import sandbox_file_read
from app.tools.sandbox.sandbox_file_write import sandbox_file_write


class FakeSandboxManager:
    def __init__(self) -> None:
        self._config = SandboxConfig(workspace_image="harness-sandbox:p1")
        self.calls: list[tuple] = []
        self.result = SandboxResult(success=True, stdout="ok\n", exit_code=0)

    @property
    def config(self) -> SandboxConfig:
        return self._config

    def execute(self, code, timeout_seconds=None, **kwargs):
        self.calls.append((code, timeout_seconds, kwargs))
        return self.result


class FakeWorkspaceManager:
    def __init__(self) -> None:
        self.write_calls: list[tuple] = []
        self.read_calls: list[tuple] = []
        self.list_calls: list[tuple] = []

    def ensure(self, session_id: str) -> Path:
        return Path("/fake/workspaces") / session_id

    def write_text(self, session_id, path, content):
        self.write_calls.append((session_id, path, content))
        return {"session_id": session_id, "path": path, "size": len(content)}

    def read_text(self, session_id, path):
        self.read_calls.append((session_id, path))
        return {
            "session_id": session_id,
            "path": path,
            "size": 5,
            "binary": False,
            "content": "hello",
            "truncated": False,
        }

    def list_files(self, session_id, path=".", *, recursive=False):
        self.list_calls.append((session_id, path, recursive))
        return {
            "session_id": session_id,
            "path": path,
            "items": [{"path": "input/a.txt", "size": 5}],
            "count": 1,
        }


# ---------------------------------------------------------------- 元数据
def test_tool_metadata() -> None:
    exec_spec = python_workspace_exec.__tool_spec__
    write_spec = sandbox_file_write.__tool_spec__
    read_spec = sandbox_file_read.__tool_spec__
    list_spec = sandbox_file_list.__tool_spec__

    assert exec_spec.name == "python_workspace_exec"
    assert exec_spec.permission == "sandbox:execute"
    assert exec_spec.risk_level == "critical"
    assert {"session_id", "code"} <= set(exec_spec.parameters["properties"])

    assert write_spec.permission == "sandbox:workspace"
    assert write_spec.risk_level == "medium"
    assert read_spec.risk_level == "low"
    assert list_spec.risk_level == "low"


# ---------------------------------------------------------------- 执行
def test_workspace_exec_forwards_path_and_image(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = FakeSandboxManager()
    monkeypatch.setattr(exec_module, "sandbox_manager", manager)
    monkeypatch.setattr(
        exec_module.workspace_manager,
        "ensure",
        lambda session_id: Path("/fake/workspaces") / session_id,
    )

    result = asyncio.run(
        python_workspace_exec(code="print(1)", session_id="s1", timeout_seconds=5)
    )

    assert result["success"] is True
    code, timeout, kwargs = manager.calls[0]
    assert code == "print(1)"
    assert timeout == 5
    assert kwargs["workspace_path"] == Path("/fake/workspaces/s1")
    assert kwargs["image"] == "harness-sandbox:p1"


def test_workspace_exec_invalid_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_error(session_id):
        raise WorkspaceError("INVALID_SESSION_ID", "bad")

    monkeypatch.setattr(exec_module.workspace_manager, "ensure", raise_error)

    result = asyncio.run(python_workspace_exec(code="print(1)", session_id="../x"))

    assert result["success"] is False
    assert "INVALID_SESSION_ID" in result["error"]


def test_workspace_exec_non_zero_exit_keeps_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = FakeSandboxManager()
    manager.result = SandboxResult(
        success=False, exit_code=2, stderr="boom", error="Python 执行失败（exit_code=2）"
    )
    monkeypatch.setattr(exec_module, "sandbox_manager", manager)
    monkeypatch.setattr(
        exec_module.workspace_manager,
        "ensure",
        lambda session_id: Path("/fake/workspaces") / session_id,
    )

    result = asyncio.run(python_workspace_exec(code="raise", session_id="s1"))

    assert result["success"] is False
    assert result["data"]["exit_code"] == 2
    assert result["data"]["stderr"] == "boom"


# ---------------------------------------------------------------- 文件
def test_file_write_success(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = FakeWorkspaceManager()
    monkeypatch.setattr(write_module, "workspace_manager", manager)

    result = sandbox_file_write(
        session_id="s1", path="input/a.txt", content="hello"
    )

    assert result["success"] is True
    assert result["data"]["size"] == 5
    assert manager.write_calls == [("s1", "input/a.txt", "hello")]


def test_file_write_error(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = FakeWorkspaceManager()

    def raise_error(*args, **kwargs):
        raise WorkspaceError("WORKSPACE_QUOTA_EXCEEDED", "too big")

    monkeypatch.setattr(manager, "write_text", raise_error)
    monkeypatch.setattr(write_module, "workspace_manager", manager)

    result = sandbox_file_write(session_id="s1", path="a", content="x")

    assert result["success"] is False
    assert "WORKSPACE_QUOTA_EXCEEDED" in result["error"]


def test_file_read_success(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = FakeWorkspaceManager()
    monkeypatch.setattr(read_module, "workspace_manager", manager)

    result = sandbox_file_read(session_id="s1", path="input/a.txt")

    assert result["success"] is True
    assert result["data"]["content"] == "hello"


def test_file_read_error(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = FakeWorkspaceManager()

    def raise_error(*args, **kwargs):
        raise WorkspaceError("FILE_NOT_FOUND", "missing")

    monkeypatch.setattr(manager, "read_text", raise_error)
    monkeypatch.setattr(read_module, "workspace_manager", manager)

    result = sandbox_file_read(session_id="s1", path="nope.txt")

    assert result["success"] is False
    assert "FILE_NOT_FOUND" in result["error"]


def test_file_list_success(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = FakeWorkspaceManager()
    monkeypatch.setattr(list_module, "workspace_manager", manager)

    result = sandbox_file_list(session_id="s1", path="input", recursive=True)

    assert result["success"] is True
    assert result["data"]["count"] == 1
    assert manager.list_calls == [("s1", "input", True)]
