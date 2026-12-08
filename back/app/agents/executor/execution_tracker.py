"""执行进度跟踪：记录每个计划步骤的状态、耗时与错误。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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


class ExecutionTracker:
    """执行进度跟踪器。"""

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

    def get(self, step: int) -> StepRecord | None:
        return self._records.get(int(step))

    # ------------------------------------------------------------------ 汇总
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

    def plan_status(self, plan: Any) -> list[dict[str, Any]]:
        """把跟踪结果回填到计划公开结构，供前端展示。"""
        public = plan.public_steps() if hasattr(plan, "public_steps") else []
        for step in public:
            record = self._records.get(int(step.get("step", 0)))
            if record is not None:
                step["status"] = record.status
                step["duration_ms"] = round(record.duration_ms, 2)
        return public

    def reset(self) -> None:
        """清空记录（同一 tracker 复用时）。"""
        self._records.clear()
        self._order.clear()
        self._perf.clear()
        self.started_at = _now_iso()
        self._started_perf = time.perf_counter()


execution_tracker = ExecutionTracker()

__all__ = ["ExecutionTracker", "StepRecord", "execution_tracker"]
