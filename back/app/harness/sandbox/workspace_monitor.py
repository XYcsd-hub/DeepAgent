"""工作区配额看门狗。

bind mount 不受容器可写层大小限制，宿主机磁盘无法由 Docker 配额兜底。
因此在容器执行期间后台轮询工作区大小与文件数，超限即回调（通常为 kill
容器），并在 ``stop()`` 时做一次收尾检查，避免"写得很快、瞬间退出"的逃逸。
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)

QUOTA_EXCEEDED = "WORKSPACE_QUOTA_EXCEEDED"


class WorkspaceMonitor:
    """工作区用量轮询器。"""

    def __init__(
        self,
        path: Path | str,
        *,
        max_bytes: int,
        max_files: int,
        interval: float = 0.5,
        on_exceed: Callable[[], None] | None = None,
    ) -> None:
        self._path = Path(path)
        self._max_bytes = max(0, int(max_bytes))
        self._max_files = max(0, int(max_files))
        self._interval = max(0.01, float(interval))
        self._on_exceed = on_exceed
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._fired = False
        self._exceeded = False
        self._reason: str | None = None
        self._usage = (0, 0)

    @property
    def exceeded(self) -> bool:
        return self._exceeded

    @property
    def reason(self) -> str | None:
        return self._reason

    @property
    def usage(self) -> tuple[int, int]:
        return self._usage

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop, daemon=True, name="sandbox-workspace-monitor"
        )
        self._thread.start()

    def stop(self, *, check_final: bool = True) -> None:
        """停止轮询；默认执行一次收尾检查。"""
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        if check_final:
            self._evaluate(*self.measure(self._path))

    # ------------------------------------------------------------------ 内部
    def _loop(self) -> None:
        while not self._stop_event.wait(self._interval):
            self._evaluate(*self.measure(self._path))
            if self._fired:
                return

    def _evaluate(self, total: int, count: int) -> None:
        if total <= self._max_bytes and count <= self._max_files:
            return
        with self._lock:
            if self._fired:
                return
            self._fired = True
            self._exceeded = True
            self._reason = QUOTA_EXCEEDED
            self._usage = (total, count)
        logger.warning(
            "沙箱工作区超限: bytes=%s/%s files=%s/%s",
            total,
            self._max_bytes,
            count,
            self._max_files,
        )
        if self._on_exceed is not None:
            try:
                self._on_exceed()
            except Exception as exc:  # pragma: no cover - 回调尽力而为
                logger.warning("工作区超限回调失败（已忽略）: %s", exc)

    @staticmethod
    def measure(path: Path | str) -> tuple[int, int]:
        """统计目录内的总字节数与文件数。"""
        base = Path(path)
        if not base.is_dir():
            return 0, 0
        total = 0
        count = 0
        for root, _dirs, files in os.walk(base):
            for name in files:
                try:
                    total += (Path(root) / name).stat().st_size
                    count += 1
                except OSError:  # pragma: no cover - 并发删除
                    continue
        return total, count


__all__ = ["WorkspaceMonitor", "QUOTA_EXCEEDED"]
