"""性能指标收集（进程内、线程安全、无外部依赖）。"""

from __future__ import annotations

import threading
import time
from typing import Any


class MetricsCollector:
    """汇总任务、工具、事件的核心运行指标。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._started_at = time.time()
        self._task_total = 0
        self._task_status: dict[str, int] = {}
        self._task_duration_sum = 0.0
        self._tool_total = 0
        self._tool_success = 0
        self._tool_failure = 0
        self._tool_stats: dict[str, dict[str, Any]] = {}
        self._event_total = 0
        self._event_types: dict[str, int] = {}

    # ------------------------------------------------------------------ 记录
    def record_task(self, status: str, duration_ms: float = 0) -> None:
        with self._lock:
            self._task_total += 1
            self._task_status[status] = self._task_status.get(status, 0) + 1
            if duration_ms and duration_ms > 0:
                self._task_duration_sum += float(duration_ms)

    def record_tool_call(self, tool: str, success: bool, duration_ms: float) -> None:
        with self._lock:
            self._tool_total += 1
            if success:
                self._tool_success += 1
            else:
                self._tool_failure += 1
            stat = self._tool_stats.setdefault(
                tool, {"calls": 0, "success": 0, "failure": 0, "total_ms": 0.0}
            )
            stat["calls"] += 1
            stat["success" if success else "failure"] += 1
            stat["total_ms"] += float(duration_ms or 0)

    def record_event(self, event_type: str) -> None:
        with self._lock:
            self._event_total += 1
            self._event_types[event_type] = self._event_types.get(event_type, 0) + 1

    # ------------------------------------------------------------------ 查询
    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            success = self._task_status.get("succeeded", 0)
            finished = success + self._task_status.get("failed", 0)
            tools = {}
            for name, stat in self._tool_stats.items():
                calls = stat["calls"] or 1
                tools[name] = {
                    "calls": stat["calls"],
                    "success": stat["success"],
                    "failure": stat["failure"],
                    "avg_ms": round(stat["total_ms"] / calls, 2),
                }
            return {
                "uptime_seconds": round(time.time() - self._started_at, 2),
                "tasks": {
                    "total": self._task_total,
                    "by_status": dict(self._task_status),
                    "success_rate": round(success / finished, 4) if finished else 0.0,
                    "avg_duration_ms": round(
                        self._task_duration_sum / self._task_total, 2
                    )
                    if self._task_total
                    else 0.0,
                },
                "tools": {
                    "total_calls": self._tool_total,
                    "success": self._tool_success,
                    "failure": self._tool_failure,
                    "by_tool": tools,
                },
                "events": {
                    "total": self._event_total,
                    "by_type": dict(self._event_types),
                },
            }

    def reset(self) -> None:
        """仅用于测试。"""
        with self._lock:
            self.__init__()  # type: ignore[misc]


metrics = MetricsCollector()
