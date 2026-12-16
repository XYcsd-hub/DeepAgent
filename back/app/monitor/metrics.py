"""性能指标收集模块（进程内、线程安全、无外部依赖）。

实现三个核心功能：
1. 任务指标：统计任务总数、各状态分布、成功率与平均耗时。
2. 工具指标：统计工具调用次数、成功/失败数与按工具维度的平均耗时。
3. 事件指标：统计事件总数与各事件类型分布。
所有写入操作通过可重入锁保护，保证多线程并发安全。

核心流程：
1. 指标初始化（MetricsCollector.__init__）
准备计数器与锁
初始化 RLock 可重入锁、启动时间，以及任务、工具、事件三类计数器与统计字典。

2. 任务记录（record_task）
记录任务状态与耗时
在锁保护下累加任务总数、对应 status 计数，以及大于 0 的 duration_ms 耗时总和。

3. 工具调用记录（record_tool_call）
记录工具调用结果
在锁保护下累加调用总数与成功/失败数，并按工具名更新调用次数、成功/失败数与累计耗时。

4. 事件记录（record_event）
统计事件类型
在锁保护下累加事件总数与对应 event_type 的出现次数。

5. 快照生成（snapshot）
输出汇总指标
在锁保护下计算运行时长、任务状态分布与成功率/平均耗时、工具调用汇总与平均耗时、事件类型分布并返回。

6. 指标重置（reset）
清空统计数据
重新执行 __init__ 重置全部计数器，仅用于测试；模块底部的全局单例 metrics 供各监控模块共用。
"""

from __future__ import annotations

import threading
import time
from typing import Any


# 指标收集器
class MetricsCollector:
    """汇总任务、工具、事件的核心运行指标。"""

    # ---- 初始化各项计数器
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
    # 记录一次任务状态与耗时
    def record_task(self, status: str, duration_ms: float = 0) -> None:
        with self._lock:
            self._task_total += 1
            self._task_status[status] = self._task_status.get(status, 0) + 1
            if duration_ms and duration_ms > 0:
                self._task_duration_sum += float(duration_ms)

    # 记录一次工具调用结果与耗时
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

    # 记录一次事件类型计数
    def record_event(self, event_type: str) -> None:
        with self._lock:
            self._event_total += 1
            self._event_types[event_type] = self._event_types.get(event_type, 0) + 1

    # ------------------------------------------------------------------ 查询
    # 生成当前指标快照
    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            # 成功率仅统计已终结（成功 + 失败）的任务
            success = self._task_status.get("succeeded", 0)
            finished = success + self._task_status.get("failed", 0)
            tools = {}
            for name, stat in self._tool_stats.items():
                calls = stat["calls"] or 1  # 防止除零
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

    # 重置所有指标
    def reset(self) -> None:
        """仅用于测试。"""
        with self._lock:
            self.__init__()  # type: ignore[misc]


# 全局单例
metrics = MetricsCollector()
