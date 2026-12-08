"""执行上下文：一次 Agent 任务运行的会话、元数据与过程事件。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.harness.event_manager.event_schema import utc_now_iso


@dataclass
class ExecutionContext:
    """单次执行的上下文对象（由 AgentRunner 创建并传递）。"""

    task_no: str
    session_id: str
    agent_name: str
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    max_events: int = 100

    def add_event(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        """记录一条执行过程事件（仅保留最近的 ``max_events`` 条）。"""
        self.events.append(
            {
                "type": str(event_type or "event"),
                "payload": dict(payload or {}),
                "timestamp": utc_now_iso(),
            }
        )
        if len(self.events) > self.max_events:
            del self.events[: len(self.events) - self.max_events]

    def set_metadata(self, key: str, value: Any) -> None:
        """写入执行元数据。"""
        self.metadata[str(key)] = value

    def elapsed_ms(self) -> float:
        """已执行时长（毫秒）。"""
        return round(
            (datetime.now(timezone.utc) - self.started_at).total_seconds() * 1000, 2
        )

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典（用于任务快照/事件负载）。"""
        return {
            "task_no": self.task_no,
            "session_id": self.session_id,
            "agent_name": self.agent_name,
            "started_at": self.started_at.isoformat(),
            "elapsed_ms": self.elapsed_ms(),
            "metadata": dict(self.metadata),
            "events": list(self.events),
        }
