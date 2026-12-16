"""
ExecutionTracker（执行进度跟踪器），主要用于 Deep Agent 中跟踪任务计划的执行过程。

它的核心作用是：记录 Agent 每个计划步骤的执行状态、开始时间、结束时间、耗时、错误信息和工具调用数量，并生成执行汇总，供前端展示任务执行进度。

简单来说，它相当于 Agent 的一个任务执行监控器。

核心流程：
1. 初始化跟踪器（ExecutionTracker.__init__）
准备记录容器
保存 task_no、启动时间与 perf_counter 起点，初始化步骤记录字典、执行顺序列表与计时字典。

2. 记录步骤开始（start_step）
创建运行中记录
从计划步骤读取编号、标题与 Agent，生成状态为 running 的 StepRecord，加入顺序列表并记录该步骤的性能计时。

3. 记录步骤结束（finish_step）
更新成功或失败状态
把状态设为 success/failed，写入结束时间、错误信息与工具数量，并根据 perf_counter 差值计算耗时 duration_ms。

4. 生成执行汇总（summary）
输出整体统计
按执行顺序汇总总数、成功、失败、运行中数量、总耗时及每个步骤的 to_dict 明细。

5. 回填计划状态（plan_status / reset）
同步展示与复用
把跟踪状态与耗时写入 plan.public_steps() 的公开步骤，reset 则清空全部记录并重置计时起点。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


# ------------------------------------------------------------------ 辅助函数
def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ------------------------------------------------------------------ 步骤记录
@dataclass
class StepRecord:
    """单个步骤的执行记录。"""

    step: int
    title: str
    agent: str
    status: str = "pending"
    started_at: str | None = None
    finished_at: str | None = None
    duration_ms: float = 0.0
    error: str | None = None
    tool_count: int = 0

    # ------------------------------------------------------------------ 转换为字典
    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "title": self.title,
            "agent": self.agent,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": round(self.duration_ms, 2),
            "error": self.error,
            "tool_count": self.tool_count,
        }

# ------------------------------------------------------------------ 执行进度跟踪器
class ExecutionTracker:
    """执行进度跟踪器。"""

    # ------------------------------------------------------------------ 初始化
    def __init__(self, task_no: str | None = None) -> None:
        self.task_no = task_no
        self.started_at = _now_iso()
        self._started_perf = time.perf_counter()
        self._records: dict[int, StepRecord] = {}
        self._order: list[int] = []
        self._perf: dict[int, float] = {}

    # ------------------------------------------------------------------ 步骤
    def start_step(self, step: Any) -> StepRecord:
        """记录步骤开始。"""
        index = int(getattr(step, "step", 0) or 0)
        record = StepRecord(
            step=index,
            title=str(getattr(step, "title", "") or ""),
            agent=str(getattr(step, "agent", "") or ""),
            status="running",
            started_at=_now_iso(),
        )
        self._records[index] = record
        if index not in self._order:
            self._order.append(index)
        self._perf[index] = time.perf_counter()
        return record

    # ------------------------------------------------------------------ 步骤结束
    def finish_step(
        self,
        step: int,
        *,
        success: bool = True,
        error: str | None = None,
        tool_count: int = 0,
    ) -> StepRecord:
        """记录步骤结束（成功/失败）。"""
        record = self._records.get(int(step)) or StepRecord(step=int(step), title="", agent="")
        record.status = "success" if success else "failed"
        record.finished_at = _now_iso()
        record.error = error
        record.tool_count = int(tool_count or 0)
        started = self._perf.get(int(step))
        if started is not None:
            record.duration_ms = (time.perf_counter() - started) * 1000
        self._records[int(step)] = record
        return record

    # ------------------------------------------------------------------ 获取步骤记录
    def get(self, step: int) -> StepRecord | None:
        return self._records.get(int(step))


    # ------------------------------------------------------------------ 执行汇总
    def summary(self) -> dict[str, Any]:
        """执行汇总：总数、成功/失败数、总耗时与步骤明细。"""
        records = [self._records[index] for index in self._order if index in self._records]
        success = sum(1 for item in records if item.status == "success")
        failed = sum(1 for item in records if item.status == "failed")
        return {
            "task_no": self.task_no,
            "started_at": self.started_at,
            "total": len(records),
            "success": success,
            "failed": failed,
            "running": sum(1 for item in records if item.status == "running"),
            "duration_ms": round((time.perf_counter() - self._started_perf) * 1000, 2),
            "steps": [item.to_dict() for item in records],
        }

    # ------------------------------------------------------------------ 计划状态
    def plan_status(self, plan: Any) -> list[dict[str, Any]]:
        """把跟踪结果回填到计划公开结构，供前端展示。"""
        public = plan.public_steps() if hasattr(plan, "public_steps") else []
        for step in public:
            record = self._records.get(int(step.get("step", 0)))
            if record is not None:
                step["status"] = record.status
                step["duration_ms"] = round(record.duration_ms, 2)
        return public

    # ------------------------------------------------------------------ 重置
    def reset(self) -> None:
        """清空记录（同一 tracker 复用时）。"""
        self._records.clear()
        self._order.clear()
        self._perf.clear()
        self.started_at = _now_iso()
        self._started_perf = time.perf_counter()


execution_tracker = ExecutionTracker()

__all__ = ["ExecutionTracker", "StepRecord", "execution_tracker"]
