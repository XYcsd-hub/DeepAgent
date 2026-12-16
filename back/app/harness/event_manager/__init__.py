"""事件管理子包：事件总线、事件管理、持久化与 SSE 推送。

职责说明：
负责 Harness 内部事件的定义、发布、订阅、持久化与前端实时推送，实现各模块之间的解耦通信。
包含以下核心模块：
1. event_schema：事件字典结构、事件类型枚举与事件构造函数。
2. event_bus：进程内线程安全事件总线，负责事件发布、订阅与 SSE 队列分发。
3. event_manager：事件统一管理入口，负责转发总线、统计与可选入库。
4. event_repository：事件持久化到 agent_events 表，数据库不可用时内存兜底。
5. sse_handler：把事件格式化为 text/event-stream 报文并构造流式响应。

核心流程：
1. 事件结构导入（event_schema）
提供事件基础类型
从 event_schema 导入 EventDict、EventTypeEnum、make_event、is_event_dict 等事件结构与构造函数。

2. 总线与管理器导入（event_bus / event_manager）
提供事件发布入口
从 event_bus 导入 EventBus 与全局单例 event_bus，从 event_manager 导入 EventManager 与全局单例 event_manager。

3. 仓储与推送导入（event_repository / sse_handler）
提供持久化与 SSE 能力
从 event_repository 导入 EventRepository 与全局单例 event_repository，从 sse_handler 导入 SSEHandler。

4. 统一导出（__all__）
对外暴露子包接口
通过 __all__ 声明事件管理子包对外导出的类型、单例与工具函数，方便上层统一引用。
"""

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
