"""事件总线：线程安全的发布 / 订阅 / SSE 队列分发。

设计要点：

* ``threading.RLock`` 保护订阅者、历史与流队列，允许在任意线程发布事件；
* 历史仅保留最近 :attr:`EventBus.HISTORY_LIMIT` 条，避免内存膨胀；
* 异步 SSE 队列使用 ``asyncio.Queue``，跨线程投递时通过
  ``loop.call_soon_threadsafe`` 完成，保证线程安全；
* 订阅者异常只记日志，绝不影响发布方。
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


def _match_type(pattern: str, event_type: str) -> bool:
    """判断订阅模式是否匹配事件类型，支持 ``*`` 与 ``prefix.*``。"""
    if pattern in {"*", event_type}:
        return True
    if pattern.endswith("*"):
        return event_type.startswith(pattern[:-1])
    return False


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


class _Stream:
    """一条 SSE 订阅记录（队列 + 所属事件循环 + 关联 ID 过滤）。"""

    __slots__ = ("queue", "loop", "correlation_id")

    def __init__(
        self,
        queue: "asyncio.Queue[EventDict]",
        loop: asyncio.AbstractEventLoop | None,
        correlation_id: str | None,
    ) -> None:
        self.queue = queue
        self.loop = loop
        self.correlation_id = correlation_id


class EventBus:
    """进程内事件总线（同步订阅 + 异步 SSE 队列）。"""

    HISTORY_LIMIT = 500

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._handlers: list[EventHandler] = []
        self._typed_handlers: dict[str, list[EventHandler]] = {}
        self._history: deque[EventDict] = deque(maxlen=self.HISTORY_LIMIT)
        self._streams: dict[asyncio.Queue[EventDict], _Stream] = {}
        self._published = 0

    # ------------------------------------------------------------------ 发布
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
    def subscribe(self, handler: EventHandler) -> None:
        """订阅全部事件。"""
        if not callable(handler):
            raise TypeError("事件处理器必须可调用")
        with self._lock:
            if handler not in self._handlers:
                self._handlers.append(handler)

    def subscribe_type(self, event_type: str, handler: EventHandler) -> None:
        """按事件类型订阅（支持 ``*`` 与 ``tool.*`` 形式）。"""
        if not callable(handler):
            raise TypeError("事件处理器必须可调用")
        with self._lock:
            items = self._typed_handlers.setdefault(str(event_type), [])
            if handler not in items:
                items.append(handler)

    def unsubscribe(self, handler: EventHandler) -> None:
        """取消订阅（同时清理全部按类型订阅）。"""
        with self._lock:
            if handler in self._handlers:
                self._handlers.remove(handler)
            for items in self._typed_handlers.values():
                if handler in items:
                    items.remove(handler)

    # ------------------------------------------------------------------ 历史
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

    def close_stream(self, queue: "asyncio.Queue[EventDict]") -> None:
        """关闭并移除一条 SSE 队列。"""
        with self._lock:
            self._streams.pop(queue, None)

    # ------------------------------------------------------------------ 维护
    def clear(self) -> None:
        """清空历史、订阅者与 SSE 队列（测试隔离用）。"""
        with self._lock:
            self._handlers.clear()
            self._typed_handlers.clear()
            self._history.clear()
            self._streams.clear()
            self._published = 0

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
