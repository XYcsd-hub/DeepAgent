"""事件统一管理：转发事件总线、统计事件、按需入库并提供 SSE 队列。

对上层只暴露本类单例，屏蔽总线与仓储细节。

职责说明：
作为业务模块发布事件与订阅事件的统一入口，协调事件总线（内存分发）与事件仓储（持久化）两层能力。
实现了六个核心功能：
1. 事件发布：转发到事件总线、累计事件统计，并按需写入事件仓储。
2. 异常隔离：发布、入库、查询过程中的异常均只记录日志，不阻断业务流程。
3. 事件查询：支持读取最近内存事件与按条件查询持久化事件。
4. 订阅管理：透传全局订阅、按类型订阅与取消订阅能力。
5. SSE 事件流：创建 / 关闭 SSE 队列，并提供自动回收队列的异步事件流。
6. 运行统计：汇总发布总数、各类型次数及总线运行状态。

核心流程：
1. 事件发布（EventManager.publish）
转发总线并统计入库
将事件转发给 EventBus.publish 分发，失败时用 make_event 兜底构造事件，随后在锁内累计总数与各类型次数，并在 persist 为真时调用 EventRepository.save 持久化。

2. 事件查询（EventManager.recent / query）
读取内存与持久化事件
recent 调用 EventBus.history 读取最近内存事件，query 调用 EventRepository.query 按事件类型与关联 ID 查询持久化事件，异常时均记录日志并返回空列表。

3. 订阅管理（EventManager.subscribe / subscribe_type / unsubscribe）
透传总线订阅能力
将全局订阅、按事件类型订阅与取消订阅请求直接转发给 EventBus 对应方法。

4. SSE 事件流（EventManager.open_stream / close_stream / stream）
提供异步事件流
open_stream 与 close_stream 转发到事件总线，stream 创建 SSE 队列后循环 yield 队列事件，生成器结束时在 finally 中自动回收队列。

5. 统计与维护（EventManager.stats / clear）
汇总运行状态与重置
stats 合并事件发布计数与 EventBus.stats 返回总线状态、订阅者数和流数量；clear 清空事件总线、事件仓储与管理器统计，供测试隔离使用。
"""

from __future__ import annotations

import logging
import threading
from typing import Any, AsyncIterator

from app.harness.event_manager.event_bus import EventBus, event_bus
from app.harness.event_manager.event_repository import EventRepository, event_repository
from app.harness.event_manager.event_schema import EventDict, EventTypeEnum

logger = logging.getLogger(__name__)


# 事件管理器：业务模块发布事件的统一入口
class EventManager:
    """事件管理器：业务模块发布事件的统一入口。"""

    # 初始化事件管理器（可注入自定义总线与仓储，默认使用全局单例）
    def __init__(
        self,
        bus: EventBus | None = None,
        repository: EventRepository | None = None,
    ) -> None:
        self._bus = bus or event_bus
        self._repository = repository or event_repository
        self._lock = threading.RLock()
        self._total = 0
        self._by_type: dict[str, int] = {}

    # ------------------------------------------------------------------ 发布
    # 发布事件：转发总线 → 统计 → 可选入库
    def publish(
        self,
        event_type: str,
        payload: dict[str, Any] | None = None,
        *,
        source: str = "system",
        correlation_id: str | None = None,
        session_id: str | None = None,
        persist: bool = True,
    ) -> EventDict:
        """发布事件：转发总线 → 统计 → 可选入库。

        任何异常都不会向上抛出，事件发布失败不能阻断业务流程。
        """
        try:
            event = self._bus.publish(
                event_type,
                payload,
                source=source,
                correlation_id=correlation_id,
                session_id=session_id,
            )
        except Exception as exc:  # pragma: no cover - 总线自身异常兜底
            logger.warning("事件发布失败(%s): %s", event_type, exc)
            from app.harness.event_manager.event_schema import make_event

            event = make_event(
                event_type,
                payload,
                source=source,
                correlation_id=correlation_id,
                session_id=session_id,
            )

        with self._lock:
            self._total += 1
            self._by_type[event_type] = self._by_type.get(event_type, 0) + 1

        if persist:
            try:
                self._repository.save(event)
            except Exception as exc:  # pragma: no cover - 仓储内部已降级
                logger.warning("事件入库失败(%s): %s", event_type, exc)
        return event

    # ------------------------------------------------------------------ 查询
    # 读取最近事件（按时间正序，可按关联 ID 过滤）
    def recent(
        self, limit: int = 50, correlation_id: str | None = None
    ) -> list[EventDict]:
        """最近事件（按时间正序）。"""
        try:
            return self._bus.history(limit=limit, correlation_id=correlation_id)
        except Exception as exc:  # pragma: no cover
            logger.warning("读取事件历史失败: %s", exc)
            return []

    # 按条件查询持久化事件（数据库优先，内存兜底）
    def query(
        self,
        *,
        event_type: str | None = None,
        correlation_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """按条件查询事件（数据库优先，内存兜底）。"""
        try:
            return self._repository.query(
                event_type=event_type,
                correlation_id=correlation_id,
                limit=limit,
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("查询事件失败: %s", exc)
            return []

    # 汇总事件发布统计与总线运行状态
    def stats(self) -> dict[str, Any]:
        """事件统计：``{"total": int, "by_type": {...}}`` 及总线状态。"""
        try:
            bus_stats = self._bus.stats()
        except Exception:  # pragma: no cover
            bus_stats = {}
        with self._lock:
            return {
                "total": self._total,
                "by_type": dict(self._by_type),
                "history": bus_stats.get("history_size", 0),
                "history_limit": bus_stats.get("history_limit", EventBus.HISTORY_LIMIT),
                "subscribers": bus_stats.get("handlers", 0)
                + bus_stats.get("typed_handlers", 0),
                "streams": bus_stats.get("streams", 0),
                "bus": bus_stats,
            }

    # ------------------------------------------------------------------ 订阅
    # 订阅全部事件
    def subscribe(self, handler: Any) -> None:
        """订阅全部事件。"""
        self._bus.subscribe(handler)

    # 按事件类型订阅
    def subscribe_type(self, event_type: str, handler: Any) -> None:
        """按事件类型订阅。"""
        self._bus.subscribe_type(event_type, handler)

    # 取消订阅
    def unsubscribe(self, handler: Any) -> None:
        """取消订阅。"""
        self._bus.unsubscribe(handler)

    # ------------------------------------------------------------------ SSE
    # 创建一条 SSE 事件队列
    def open_stream(self, correlation_id: str | None = None) -> Any:
        """创建 SSE 事件队列。"""
        return self._bus.open_stream(correlation_id=correlation_id)

    # 关闭并移除一条 SSE 事件队列
    def close_stream(self, queue: Any) -> None:
        """关闭 SSE 事件队列。"""
        self._bus.close_stream(queue)

    # 异步事件流：持续消费队列并在结束时自动回收
    async def stream(
        self, correlation_id: str | None = None
    ) -> AsyncIterator[EventDict]:
        """异步事件流，可直接交给 ``SSEHandler.stream_response``。

        客户端断开（生成器被关闭）时自动回收队列，避免句柄泄漏。
        """
        queue = self.open_stream(correlation_id=correlation_id)
        try:
            while True:
                yield await queue.get()
        finally:
            self.close_stream(queue)

    # ------------------------------------------------------------------ 维护
    # 清空事件历史、仓储与统计（测试隔离用）
    def clear(self) -> None:
        """清空事件历史与统计（测试隔离用）。"""
        self._bus.clear()
        self._repository.clear()
        with self._lock:
            self._total = 0
            self._by_type.clear()


# 全局单例：其它模块直接 ``from app.harness.event_manager.event_manager import event_manager``
event_manager = EventManager()

__all__ = ["EventManager", "EventTypeEnum", "event_manager"]
