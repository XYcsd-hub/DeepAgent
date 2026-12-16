"""事件追踪监控模块。

负责查询系统事件流并汇总事件统计信息：
1. 最近事件：从 ``event_manager`` 获取最近 N 条事件。
2. 链路追踪：按 ``correlation_id`` 从事件总线历史中找到同一条链路的事件。
3. 事件统计：合并本地指标与事件管理器统计结果；依赖异常时安全降级。

核心流程：
1. 最近事件查询（EventMonitor.recent）
读取事件流
导入 event_manager 并调用 recent(limit) 返回最近事件列表，异常时返回空列表。

2. 链路追踪（EventMonitor.trace）
按关联 ID 追踪事件
导入 event_bus 并调用 history(500, correlation_id=...) 获取同一链路的事件，异常时返回空列表。

3. 事件统计（EventMonitor.stats）
汇总指标数据
先取 metrics.snapshot() 中的 events 统计，再尝试合并 event_manager.stats() 的结果，异常时保留本地统计。

4. 单例导出（event_monitor）
提供全局实例
模块底部创建 EventMonitor 全局单例 event_monitor 供外部查询使用。
"""

from __future__ import annotations

from typing import Any

from app.monitor.metrics import metrics


# 事件监控器
class EventMonitor:
    # ---- 获取最近事件列表
    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        try:
            from app.harness.event_manager.event_manager import event_manager

            return event_manager.recent(limit)
        except Exception:
            return []

    # ---- 按关联 ID 追踪完整事件链路
    def trace(self, correlation_id: str) -> list[dict[str, Any]]:
        try:
            from app.harness.event_manager.event_bus import event_bus

            return event_bus.history(500, correlation_id=correlation_id)
        except Exception:
            return []

    # ---- 汇总事件统计（本地指标 + 事件总线统计）
    def stats(self) -> dict[str, Any]:
        event_stats = metrics.snapshot()["events"]
        try:
            from app.harness.event_manager.event_manager import event_manager

            bus_stats = event_manager.stats()
            event_stats = {**event_stats, **bus_stats}
        except Exception:
            pass
        return event_stats


# 全局单例
event_monitor = EventMonitor()
