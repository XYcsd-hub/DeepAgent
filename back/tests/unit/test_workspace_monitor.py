"""工作区配额看门狗单元测试。

核心流程：
1. 统计目录用量（test_measure_reports_bytes_and_count）
验证递归字节数与文件数
在临时目录写入两个文件，调用 WorkspaceMonitor.measure 断言返回总字节 7 与文件数 2。

2. 超字节触发（test_triggers_on_bytes）
验证字节配额触发回调
启动带 10 字节上限与 on_exceed 事件的监视器，写入超大文件后等待事件置位，停止后断言 exceeded 与 reason。

3. 超文件数触发（test_triggers_on_file_count）
验证文件数量配额
启动 max_files=1 的监视器并写入两个文件，轮询等待 monitor.exceeded 变为 True。

4. 未超限保持安静（test_stays_quiet_within_limits）
验证正常范围内不触发
写入未超限文件运行一段时间后停止，断言 exceeded 为 False。

5. 收尾检查与回调容错（test_final_check_catches_fast_writer / test_callback_exception_is_swallowed）
验证停止时复查与异常吞掉
未启动直接 stop 仍检查并发现超限，回调抛出异常时断言异常被吞掉且 exceeded 仍置位。
"""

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
