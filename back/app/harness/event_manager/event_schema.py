"""事件结构定义：事件字典、事件类型枚举与事件构造函数。

事件是 Harness 内部各模块解耦的主要手段：工具调用、任务状态、审批、
生命周期变更都会以事件形式发布，前端通过 SSE 实时消费。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from app.core.constants import EventType

# 事件字典结构说明（运行期就是一个普通 dict）：
# {
#   "id": str, "type": str, "source": str,
#   "correlation_id": str | None, "session_id": str | None,
#   "timestamp": str, "payload": dict,
# }
EventDict = dict[str, Any]


class EventTypeEnum(str, Enum):
    """事件类型枚举（复用 constants.EventType 的取值）。"""

    TASK_CREATED = EventType.TASK_CREATED
    TASK_STARTED = EventType.TASK_STARTED
    TASK_PROGRESS = EventType.TASK_PROGRESS
    TASK_COMPLETED = EventType.TASK_COMPLETED
    TASK_FAILED = EventType.TASK_FAILED

    AGENT_THINKING = EventType.AGENT_THINKING
    AGENT_MESSAGE = EventType.AGENT_MESSAGE

    TOOL_CALL = EventType.TOOL_CALL
    TOOL_RESULT = EventType.TOOL_RESULT

    APPROVAL_REQUIRED = EventType.APPROVAL_REQUIRED
    APPROVAL_DECIDED = EventType.APPROVAL_DECIDED

    MESSAGE_CREATED = EventType.MESSAGE_CREATED
    LOGISTICS_ALERT = EventType.LOGISTICS_ALERT
    SYSTEM = EventType.SYSTEM

    # Harness 扩展事件（不修改 constants，仅在此补充）
    LIFECYCLE_CHANGED = "lifecycle.changed"
    MEMORY_UPDATED = "memory.updated"
    SKILL_LOADED = "skill.loaded"
    RUNTIME_STATUS = "runtime.status"

    @classmethod
    def values(cls) -> list[str]:
        """返回全部事件类型取值。"""
        return [item.value for item in cls]

    @classmethod
    def has(cls, value: str) -> bool:
        """判断给定字符串是否为合法事件类型。"""
        return value in cls.values()


def utc_now() -> datetime:
    """当前 UTC 时间（统一时间基准）。"""
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    """当前 UTC 时间的 ISO 字符串。"""
    return utc_now().isoformat()


def make_event(
    type: str,
    payload: dict[str, Any] | None = None,
    *,
    source: str = "system",
    correlation_id: str | None = None,
    session_id: str | None = None,
) -> EventDict:
    """构造一条标准事件字典。

    :param type: 事件类型，建议使用 :class:`EventTypeEnum` 或 constants.EventType
    :param payload: 事件负载（可序列化为 JSON 的字典）
    :param source: 事件来源模块名
    :param correlation_id: 关联 ID（通常为 task_no，用于串联一次执行链路）
    :param session_id: 会话 ID（用于前端按会话过滤）
    """
    return {
        "id": uuid.uuid4().hex,
        "type": str(type or EventType.SYSTEM),
        "source": str(source or "system"),
        "correlation_id": correlation_id,
        "session_id": session_id,
        "timestamp": utc_now_iso(),
        "payload": dict(payload or {}),
    }


def is_event_dict(value: Any) -> bool:
    """粗略校验对象是否为合法事件字典。"""
    return isinstance(value, dict) and isinstance(value.get("type"), str)
