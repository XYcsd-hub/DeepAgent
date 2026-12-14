"""工作区配额看门狗单元测试。"""

from __future__ import annotations

import threading
import time

from app.harness.sandbox.workspace_monitor import WorkspaceMonitor


def _wait(predicate, timeout: float = 3.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_measure_reports_bytes_and_count(tmp_path) -> None:
    (tmp_path / "a").write_bytes(b"12345")
    (tmp_path / "b").write_bytes(b"67")
    assert WorkspaceMonitor.measure(tmp_path) == (7, 2)


def test_triggers_on_bytes(tmp_path) -> None:
    hit = threading.Event()
    monitor = WorkspaceMonitor(
        tmp_path, max_bytes=10, max_files=100, interval=0.05, on_exceed=hit.set
    )
    monitor.start()
    try:
        (tmp_path / "big.bin").write_bytes(b"x" * 100)
        assert hit.wait(3.0)
    finally:
        monitor.stop()
    assert monitor.exceeded is True
    assert monitor.reason == "WORKSPACE_QUOTA_EXCEEDED"


def test_triggers_on_file_count(tmp_path) -> None:
    monitor = WorkspaceMonitor(
        tmp_path, max_bytes=10_000, max_files=1, interval=0.05
    )
    monitor.start()
    try:
        (tmp_path / "a").write_text("a", encoding="utf-8")
        (tmp_path / "b").write_text("b", encoding="utf-8")
        assert _wait(lambda: monitor.exceeded, 3.0)
    finally:
        monitor.stop()


def test_stays_quiet_within_limits(tmp_path) -> None:
    monitor = WorkspaceMonitor(
        tmp_path, max_bytes=10_000, max_files=100, interval=0.05
    )
    monitor.start()
    try:
        (tmp_path / "a").write_text("ok", encoding="utf-8")
        time.sleep(0.2)
    finally:
        monitor.stop()
    assert monitor.exceeded is False


def test_final_check_catches_fast_writer(tmp_path) -> None:
    monitor = WorkspaceMonitor(tmp_path, max_bytes=10, max_files=100)
    (tmp_path / "big.bin").write_bytes(b"x" * 100)
    monitor.stop()  # 未 start，也应执行收尾检查
    assert monitor.exceeded is True


def test_callback_exception_is_swallowed(tmp_path) -> None:
    def boom() -> None:
        raise RuntimeError("kill failed")

    monitor = WorkspaceMonitor(
        tmp_path, max_bytes=10, max_files=100, interval=0.05, on_exceed=boom
    )
    monitor.start()
    try:
        (tmp_path / "big.bin").write_bytes(b"x" * 100)
        assert _wait(lambda: monitor.exceeded, 3.0)
    finally:
        monitor.stop()
