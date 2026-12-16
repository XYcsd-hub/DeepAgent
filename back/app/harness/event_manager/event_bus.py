"""事件总线：线程安全的发布 / 订阅 / SSE 队列分发。

职责说明：
作为进程内的事件中枢，负责把业务模块发布的事件分发给同步订阅者与前端 SSE 事件流。
实现了五个核心功能：
1. 事件发布：生成事件字典、写入近期历史并记录发布统计。
2. 同步订阅：支持全局订阅与按事件类型订阅（支持 ``*`` 与 ``prefix.*`` 匹配）。
3. SSE 分发：为每个 SSE 连接维护独立队列，支持按 correlation_id 过滤事件。
4. 跨线程安全：通过事件循环 ``call_soon_threadsafe`` 把事件安全投递到异步队列。
5. 历史与统计：保留最近若干条事件，提供运行状态快照，便于排障与展示。

设计要点：

* ``threading.RLock`` 保护订阅者、历史与流队列，允许在任意线程发布事件；
* 历史仅保留最近 :attr:`EventBus.HISTORY_LIMIT` 条，避免内存膨胀；
* 异步 SSE 队列使用 ``asyncio.Queue``，跨线程投递时通过
  ``loop.call_soon_threadsafe`` 完成，保证线程安全；
* 订阅者异常只记日志，绝不影响发布方。

核心流程：
1. 事件发布（EventBus.publish）
生成并分发事件
调用 make_event 构造标准事件字典，在锁内写入历史、累计发布次数并快照订阅者与 SSE 流，随后同步调用全局与按类型匹配的处理器，再按 correlation_id 投递到各 SSE 队列，并记录事件指标。

2. 订阅管理（EventBus.subscribe / subscribe_type / unsubscribe）
注册与移除事件处理函数
在 RLock 保护下维护全局处理器列表与按类型处理器字典，按类型订阅通过 _match_type 支持 ``*`` 与 ``prefix.*`` 通配匹配。

3. SSE 队列分发（EventBus.open_stream / close_stream / _deliver）
维护 SSE 订阅队列
open_stream 创建带容量上限的 asyncio.Queue 与 _Stream 记录并绑定当前事件循环，publish 时通过 _deliver 使用 call_soon_threadsafe 跨线程安全投递，close_stream 负责关闭并移除队列。

4. 事件历史查询（EventBus.history）
读取最近事件
从有界 deque 历史中按 correlation_id 过滤事件，按时间正序返回最近 limit 条记录。

5. 状态维护与统计（EventBus.stats / clear）
提供排障与测试隔离
stats 汇总发布总数、历史容量、订阅者数量、SSE 流数量与各类型事件计数；clear 清空订阅者、历史、SSE 队列与发布计数，供测试隔离使用。
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections import deque
from typing import Any, Callable

from app.harness.event_manager.event_schema import (
    EventDict,
    make_event,
)

logger = logging.getLogger(__name__)

EventHandler = Callable[[EventDict], None]


# 判断订阅模式是否匹配事件类型（支持 * 与 prefix.*）
def _match_type(pattern: str, event_type: str) -> bool:
    """判断订阅模式是否匹配事件类型，支持 ``*`` 与 ``prefix.*``。"""
    if pattern in {"*", event_type}:
        return True
    if pattern.endswith("*"):
        return event_type.startswith(pattern[:-1])
    return False


# 安全投递事件到异步队列：队列满时丢弃最旧事件后重试
def _safe_put(queue: "asyncio.Queue[EventDict]", event: EventDict) -> None:
    """向队列投递事件；队列满时丢弃最旧的一条。"""
    try:
        queue.put_nowait(event)
    except asyncio.QueueFull:
        try:
            queue.get_nowait()
        except Exception:  # pragma: no cover - 并发取空
            pass
        try:
            queue.put_nowait(event)
        except Exception:  # pragma: no cover
            logger.warning("SSE 队列已满，事件被丢弃: %s", event.get("type"))


# 一条 SSE 订阅记录：保存队列、所属事件循环与过滤条件
class _Stream:
    """一条 SSE 订阅记录（队列 + 所属事件循环 + 关联 ID 过滤）。"""

    __slots__ = ("queue", "loop", "correlation_id")

    # 初始化 SSE 订阅记录
    def __init__(
        self,
        queue: "asyncio.Queue[EventDict]",
        loop: asyncio.AbstractEventLoop | None,
        correlation_id: str | None,
    ) -> None:
        self.queue = queue
        self.loop = loop
        self.correlation_id = correlation_id


# 进程内事件总线：负责发布、订阅、历史与 SSE 队列分发
class EventBus:
    """进程内事件总线（同步订阅 + 异步 SSE 队列）。"""

    HISTORY_LIMIT = 500

    # 初始化总线内部状态（锁、订阅者、历史与 SSE 流）
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._handlers: list[EventHandler] = []
        self._typed_handlers: dict[str, list[EventHandler]] = {}
        self._history: deque[EventDict] = deque(maxlen=self.HISTORY_LIMIT)
        self._streams: dict[asyncio.Queue[EventDict], _Stream] = {}
        self._published = 0

    # ------------------------------------------------------------------ 发布
    # 发布事件：写入历史并分发给同步订阅者与 SSE 流
    def publish(
        self,
        event_type: str,
        payload: dict[str, Any] | None = None,
        *,
        source: str = "system",
        correlation_id: str | None = None,
        session_id: str | None = None,
    ) -> EventDict:
        """发布一个事件并分发给所有订阅者与 SSE 流。"""
        event = make_event(
            event_type,
            payload,
            source=source,
            correlation_id=correlation_id,
            session_id=session_id,
        )
        with self._lock:
            self._history.append(event)
            self._published += 1
            handlers = list(self._handlers)
            typed_handlers = [
                handler
                for pattern, items in self._typed_handlers.items()
                if _match_type(pattern, event["type"])
                for handler in items
            ]
            streams = list(self._streams.values())

        for handler in handlers + typed_handlers:
            try:
                handler(event)
            except Exception as exc:  # pragma: no cover - 订阅者异常隔离
                logger.warning("事件订阅者执行失败(%s): %s", event["type"], exc)

        for stream in streams:
            if (
                stream.correlation_id
                and stream.correlation_id != event.get("correlation_id")
            ):
                continue
            self._deliver(stream, event)

        # 统一记录事件指标（metrics 模块只依赖标准库）
        try:
            from app.monitor.metrics import metrics

            metrics.record_event(event["type"])
        except Exception:  # pragma: no cover
            pass

        return event

    # 把事件投递到指定 SSE 流（优先走事件循环线程安全投递）
    @staticmethod
    def _deliver(stream: _Stream, event: EventDict) -> None:
        """把事件投递到指定 SSE 流（跨线程安全）。"""
        loop = stream.loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(_safe_put, stream.queue, event)
                return
            except RuntimeError:  # pragma: no cover - 事件循环已关闭
                pass
        _safe_put(stream.queue, event)

    # ------------------------------------------------------------------ 订阅
    # 订阅全部事件
    def subscribe(self, handler: EventHandler) -> None:
        """订阅全部事件。"""
        if not callable(handler):
            raise TypeError("事件处理器必须可调用")
        with self._lock:
            if handler not in self._handlers:
                self._handlers.append(handler)

    # 按事件类型（或通配模式）订阅
    def subscribe_type(self, event_type: str, handler: EventHandler) -> None:
        """按事件类型订阅（支持 ``*`` 与 ``tool.*`` 形式）。"""
        if not callable(handler):
            raise TypeError("事件处理器必须可调用")
        with self._lock:
            items = self._typed_handlers.setdefault(str(event_type), [])
            if handler not in items:
                items.append(handler)

    # 取消订阅（全局订阅与按类型订阅一并移除）
    def unsubscribe(self, handler: EventHandler) -> None:
        """取消订阅（同时清理全部按类型订阅）。"""
        with self._lock:
            if handler in self._handlers:
                self._handlers.remove(handler)
            for items in self._typed_handlers.values():
                if handler in items:
                    items.remove(handler)

    # ------------------------------------------------------------------ 历史
    # 查询最近事件，可按关联 ID 过滤
    def history(
        self, limit: int = 100, correlation_id: str | None = None
    ) -> list[EventDict]:
        """返回最近事件（按时间正序），可按 correlation_id 过滤。"""
        limit = max(1, int(limit or 1))
        with self._lock:
            items = list(self._history)
        if correlation_id:
            items = [
                item for item in items if item.get("correlation_id") == correlation_id
            ]
        return items[-limit:]

    # ------------------------------------------------------------------ SSE
    # 创建一条 SSE 订阅队列并登记到总线
    def open_stream(
        self, correlation_id: str | None = None
    ) -> "asyncio.Queue[EventDict]":
        """创建一条 SSE 事件队列（供 ``/events/stream`` 使用）。"""
        queue: "asyncio.Queue[EventDict]" = asyncio.Queue(maxsize=self.HISTORY_LIMIT)
        try:
            loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        stream = _Stream(queue, loop, correlation_id)
        with self._lock:
            self._streams[queue] = stream
        return queue

    # 关闭并从总线移除一条 SSE 队列
    def close_stream(self, queue: "asyncio.Queue[EventDict]") -> None:
        """关闭并移除一条 SSE 队列。"""
        with self._lock:
            self._streams.pop(queue, None)

    # ------------------------------------------------------------------ 维护
    # 清空总线状态（测试隔离用）
    def clear(self) -> None:
        """清空历史、订阅者与 SSE 队列（测试隔离用）。"""
        with self._lock:
            self._handlers.clear()
            self._typed_handlers.clear()
            self._history.clear()
            self._streams.clear()
            self._published = 0

    # 获取总线运行状态快照
    def stats(self) -> dict[str, Any]:
        """总线运行状态快照。"""
        with self._lock:
            by_type: dict[str, int] = {}
            for event in self._history:
                key = str(event.get("type"))
                by_type[key] = by_type.get(key, 0) + 1
            return {
                "published": self._published,
                "history_size": len(self._history),
                "history_limit": self.HISTORY_LIMIT,
                "handlers": len(self._handlers),
                "typed_handlers": sum(
                    len(items) for items in self._typed_handlers.values()
                ),
                "streams": len(self._streams),
                "by_type": by_type,
            }


# 全局单例：其它模块直接 ``from app.harness.event_manager.event_bus import event_bus``
event_bus = EventBus()
