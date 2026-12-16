"""事件结构定义：事件字典、事件类型枚举与事件构造函数。

事件是 Harness 内部各模块解耦的主要手段：工具调用、任务状态、审批、
生命周期变更都会以事件形式发布，前端通过 SSE 实时消费。

核心功能：
1. 事件类型枚举 EventTypeEnum：复用全局事件常量并补充 Harness 扩展事件。
2. 时间工具：提供统一的 UTC 时间与 ISO 字符串。
3. 事件构造：通过 make_event 生成带唯一 ID、来源与关联信息的事件字典。
4. 事件校验：通过 is_event_dict 粗略校验事件结构是否合法。

核心流程：
1. 事件类型枚举（EventTypeEnum）
统一事件类型常量
复用 constants.EventType 的取值并补充 LIFECYCLE_CHANGED、MEMORY_UPDATED 等 Harness 扩展事件，提供 values 与 has 方法查询合法取值。

2. 时间基准（utc_now / utc_now_iso）
生成统一时间戳
utc_now 返回当前 UTC datetime，utc_now_iso 将其转换为 ISO 格式字符串供事件 timestamp 字段使用。

3. 事件构造（make_event）
生成标准事件字典
补齐唯一 id、type、source、correlation_id、session_id、timestamp 与 payload 字段，payload 缺省为空字典。

4. 事件校验（is_event_dict）
粗略结构判断
判断对象是否为字典且包含字符串类型的 type 字段。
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


# 事件类型枚举：统一约束事件名称，避免各模块散落硬编码字符串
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

    # 返回全部事件类型取值列表
    @classmethod
    def values(cls) -> list[str]:
        """返回全部事件类型取值。"""
        return [item.value for item in cls]

    # 判断字符串是否属于已定义事件类型
    @classmethod
    def has(cls, value: str) -> bool:
        """判断给定字符串是否为合法事件类型。"""
        return value in cls.values()


# 获取当前 UTC 时间
def utc_now() -> datetime:
    """当前 UTC 时间（统一时间基准）。"""
    return datetime.now(timezone.utc)


# 获取当前 UTC 时间的 ISO 字符串
def utc_now_iso() -> str:
    """当前 UTC 时间的 ISO 字符串。"""
    return utc_now().isoformat()


# 构造标准事件字典（补齐 ID、来源、时间等公共字段）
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


# 粗略校验对象是否为合法事件字典
def is_event_dict(value: Any) -> bool:
    """粗略校验对象是否为合法事件字典。"""
    return isinstance(value, dict) and isinstance(value.get("type"), str)
