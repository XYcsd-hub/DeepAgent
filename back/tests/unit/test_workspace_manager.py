"""会话工作区管理单元测试。

核心流程：
1. 构造受限工作区管理器（manager fixture）
使用临时目录与配额
以 tmp_path 作为 workspace_dir，配置 1024 字节总量、512 字节单文件、3 个文件与 1 天 TTL 创建 WorkspaceManager。

2. 目录创建与路径安全（test_ensure_creates_input_and_output / test_invalid_session_id_rejected / test_resolve_rejects_escape_paths / test_symlink_escape_is_rejected）
验证工作区目录与越界防护
断言 ensure 创建 input/output，非法 session_id、../ 或绝对路径及符号链接逃逸均抛出 WorkspaceError。

3. 文件读写与列表（test_write_read_list_delete / test_binary_read_returns_metadata）
验证文件操作语义
写入文本后校验大小、读取内容与递归列表，删除后再读抛出错误，二进制文件读取返回元数据且 content 为 None。

4. 配额与覆盖（test_write_enforces_file_size / test_write_enforces_total_quota / test_write_enforces_file_count / test_overwrite_does_not_double_count_quota）
验证文件大小、总量与数量限制
分别断言超单文件、超总量、超文件数返回对应 WorkspaceError 错误码，覆盖写入同路径不重复计费。

5. 信息与过期清理（test_info_and_delete_workspace / test_cleanup_expired_removes_old_workspace / test_cleanup_keeps_fresh_workspace）
验证统计与清理
断言 info 统计文件数与字节数、delete_workspace 后不存在，通过 utime 将目录置旧后 cleanup_expired 只删除过期工作区并保留新目录。
"""

from __future__ import annotations

import os
import time

import pytest

from app.harness.sandbox.sandbox_config import SandboxConfig
from app.harness.sandbox.workspace_manager import WorkspaceError, WorkspaceManager


@pytest.fixture()
def manager(tmp_path) -> WorkspaceManager:
    config = SandboxConfig(
        workspace_dir=str(tmp_path / "ws"),
        workspace_max_bytes=1024,
        workspace_max_file_bytes=512,
        workspace_max_files=3,
        workspace_ttl_days=1,
    )
    return WorkspaceManager(config=config)


def test_ensure_creates_input_and_output(manager: WorkspaceManager) -> None:
    path = manager.ensure("sess-1")
    assert (path / "input").is_dir()
    assert (path / "output").is_dir()


@pytest.mark.parametrize(
    "session_id", ["../x", "a/b", "a\\b", "", "x" * 65, "a.b", "会话"]
)
def test_invalid_session_id_rejected(
    manager: WorkspaceManager, session_id: str
) -> None:
    with pytest.raises(WorkspaceError):
        manager.ensure(session_id)


@pytest.mark.parametrize(
    "path", ["../x", "../../etc/passwd", "/etc/passwd", "C:\\Windows\\win.ini"]
)
def test_resolve_rejects_escape_paths(
    manager: WorkspaceManager, path: str
) -> None:
    manager.ensure("s1")
    with pytest.raises(WorkspaceError):
        manager.resolve("s1", path)


def test_symlink_escape_is_rejected(manager: WorkspaceManager, tmp_path) -> None:
    base = manager.ensure("s1")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    link = base / "link.txt"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("当前环境不允许创建符号链接")
    with pytest.raises(WorkspaceError):
        manager.resolve("s1", "link.txt")


def test_write_read_list_delete(manager: WorkspaceManager) -> None:
    stored = manager.write_text("s1", "input/a.txt", "hello")
    assert stored["size"] == 5

    data = manager.read_text("s1", "input/a.txt")
    assert data["content"] == "hello"
    assert data["binary"] is False
    assert data["truncated"] is False

    listing = manager.list_files("s1", ".", recursive=True)
    paths = {item["path"] for item in listing["items"]}
    assert "input/a.txt" in paths

    manager.delete("s1", "input/a.txt")
    with pytest.raises(WorkspaceError):
        manager.read_text("s1", "input/a.txt")


def test_binary_read_returns_metadata(manager: WorkspaceManager) -> None:
    manager.write_bytes("s1", "input/x.bin", b"\x00\x01\x02")
    data = manager.read_text("s1", "input/x.bin")
    assert data["binary"] is True
    assert data["content"] is None
    assert data["size"] == 3


def test_write_enforces_file_size(manager: WorkspaceManager) -> None:
    with pytest.raises(WorkspaceError) as exc_info:
        manager.write_text("s1", "input/big.txt", "x" * 513)
    assert exc_info.value.code == "WORKSPACE_FILE_TOO_LARGE"


def test_write_enforces_total_quota(tmp_path) -> None:
    config = SandboxConfig(
        workspace_dir=str(tmp_path / "ws"),
        workspace_max_bytes=400,
        workspace_max_file_bytes=400,
    )
    manager = WorkspaceManager(config=config)
    manager.write_text("s1", "input/a.txt", "x" * 300)
    with pytest.raises(WorkspaceError) as exc_info:
        manager.write_text("s1", "input/b.txt", "x" * 300)
    assert exc_info.value.code == "WORKSPACE_QUOTA_EXCEEDED"


def test_write_enforces_file_count(tmp_path) -> None:
    config = SandboxConfig(
        workspace_dir=str(tmp_path / "ws"),
        workspace_max_files=2,
    )
    manager = WorkspaceManager(config=config)
    manager.write_text("s1", "input/a.txt", "a")
    manager.write_text("s1", "input/b.txt", "b")
    with pytest.raises(WorkspaceError) as exc_info:
        manager.write_text("s1", "input/c.txt", "c")
    assert exc_info.value.code == "WORKSPACE_QUOTA_EXCEEDED"


def test_overwrite_does_not_double_count_quota(tmp_path) -> None:
    config = SandboxConfig(
        workspace_dir=str(tmp_path / "ws"),
        workspace_max_bytes=400,
        workspace_max_file_bytes=400,
    )
    manager = WorkspaceManager(config=config)
    manager.write_text("s1", "input/a.txt", "x" * 300)
    stored = manager.write_text("s1", "input/a.txt", "y" * 300)
    assert stored["size"] == 300


def test_info_and_delete_workspace(manager: WorkspaceManager) -> None:
    manager.write_text("s1", "input/a.txt", "hello")
    info = manager.info("s1")
    assert info["exists"] is True
    assert info["file_count"] == 1
    assert info["total_bytes"] == 5

    manager.delete_workspace("s1")
    assert manager.info("s1")["exists"] is False


def test_cleanup_expired_removes_old_workspace(manager: WorkspaceManager) -> None:
    path = manager.ensure("old")
    old = time.time() - 3 * 24 * 3600
    os.utime(path, (old, old))

    removed = manager.cleanup_expired()
    assert removed == ["old"]
    assert not path.exists()


def test_cleanup_keeps_fresh_workspace(manager: WorkspaceManager) -> None:
    path = manager.ensure("fresh")
    removed = manager.cleanup_expired()
    assert removed == []
    assert path.exists()
