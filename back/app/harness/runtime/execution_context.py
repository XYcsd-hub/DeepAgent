"""
执行上下文：一次 Agent 任务运行的会话、元数据与过程事件。

核心功能：
1. 保存任务编号、会话 ID、Agent 名称与开始时间等基础信息。
2. 维护执行过程中的元数据（metadata）与过程事件（events）列表。
3. 通过 add_event() 追加事件并自动裁剪为最近 max_events 条，防止内存无限增长。
4. 提供 elapsed_ms() 计算已执行耗时，to_dict() 输出任务快照/事件负载。

核心流程：
1. 上下文初始化（ExecutionContext）
保存任务标识
数据类保存 task_no、session_id、agent_name、开始时间、metadata、events 与 max_events 上限。

2. 过程事件记录（add_event）
追加执行事件
向 events 写入带类型、负载与 UTC 时间戳的事件，超过 max_events 时删除最旧记录。

3. 元数据写入（set_metadata）
补充运行元数据
按字符串键把值写入 metadata 字典。

4. 耗时计算与序列化（elapsed_ms / to_dict）
输出任务快照数据
根据 started_at 计算毫秒耗时，to_dict 汇总基础字段、metadata 与 events。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.harness.event_manager.event_schema import utc_now_iso


# 单次执行的上下文对象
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

    # ---- 记录执行过程事件
    def add_event(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        """记录一条执行过程事件（仅保留最近的 ``max_events`` 条）。"""
        self.events.append(
            {
                "type": str(event_type or "event"),
                "payload": dict(payload or {}),
                "timestamp": utc_now_iso(),
            }
        )
        # 超出上限时从头部删除最旧的事件
        if len(self.events) > self.max_events:
            del self.events[: len(self.events) - self.max_events]

    # ---- 写入执行元数据
    def set_metadata(self, key: str, value: Any) -> None:
        """写入执行元数据。"""
        self.metadata[str(key)] = value

    # ---- 计算已执行时长
    def elapsed_ms(self) -> float:
        """已执行时长（毫秒）。"""
        return round(
            (datetime.now(timezone.utc) - self.started_at).total_seconds() * 1000, 2
        )

    # ---- 序列化为字典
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
