"""Agent 任务监控模块。

组合任务调度器与进程内运行指标，提供任务维度监控视图：
1. 运行中任务列表：从 ``task_scheduler`` 快照中筛选 status=running 的任务。
2. 任务总览：合并指标统计与调度器快照；调度器不可用时安全降级为空结构。

核心流程：
1. 运行中任务筛选（TaskMonitor.list_running）
列出正在运行的任务
导入 task_scheduler 并调用 snapshot()，筛选 status 为 running 的任务列表，异常时返回空列表。

2. 任务指标合并（TaskMonitor.snapshot）
生成任务监控视图
读取 metrics.snapshot()["tasks"] 与 task_scheduler.snapshot()，调度器异常时降级为默认空结构，返回 metrics、scheduler 与 running 字段。

3. 单例导出（task_monitor）
提供全局实例
模块底部创建 TaskMonitor 全局单例 task_monitor 供监控接口使用。
"""

from __future__ import annotations

from typing import Any

from app.monitor.metrics import metrics


# 任务监控器
class TaskMonitor:
    """组合任务调度器与运行指标。"""

    # ---- 列出当前运行中的任务
    def list_running(self) -> list[dict[str, Any]]:
        try:
            from app.harness.runtime.task_scheduler import task_scheduler

            snapshot = task_scheduler.snapshot()
            return [item for item in snapshot.get("tasks", []) if item.get("status") == "running"]
        except Exception:
            return []

    # ---- 生成任务指标与调度器快照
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


# 全局单例
task_monitor = TaskMonitor()
