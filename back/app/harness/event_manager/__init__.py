"""事件管理子包：事件总线、事件管理、持久化与 SSE 推送。"""

from app.harness.event_manager.event_bus import EventBus, event_bus
from app.harness.event_manager.event_manager import EventManager, event_manager
from app.harness.event_manager.event_repository import EventRepository, event_repository
from app.harness.event_manager.event_schema import (
    EventDict,
    EventTypeEnum,
    is_event_dict,
    make_event,
)
from app.harness.event_manager.sse_handler import SSEHandler

__all__ = [
    "EventDict",
    "EventTypeEnum",
    "make_event",
    "is_event_dict",
    "EventBus",
    "event_bus",
    "EventRepository",
    "event_repository",
    "EventManager",
    "event_manager",
    "SSEHandler",
]
