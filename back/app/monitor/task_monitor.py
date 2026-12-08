"""Agent 任务监控。"""

from __future__ import annotations

from typing import Any

from app.monitor.metrics import metrics


class TaskMonitor:
    """组合任务调度器与运行指标。"""

    def list_running(self) -> list[dict[str, Any]]:
        try:
            from app.harness.runtime.task_scheduler import task_scheduler

            snapshot = task_scheduler.snapshot()
            return [item for item in snapshot.get("tasks", []) if item.get("status") == "running"]
        except Exception:
            return []

    def snapshot(self) -> dict[str, Any]:
        task_metrics = metrics.snapshot()["tasks"]
        scheduler: dict[str, Any] = {}
        try:
            from app.harness.runtime.task_scheduler import task_scheduler

            scheduler = task_scheduler.snapshot()
        except Exception:
            scheduler = {"running": 0, "pending": 0, "max_concurrency": 0, "tasks": []}
        return {
            "metrics": task_metrics,
            "scheduler": scheduler,
            "running": scheduler.get("running", 0),
        }


task_monitor = TaskMonitor()
