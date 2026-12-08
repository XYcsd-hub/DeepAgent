"""事件追踪监控。"""

from __future__ import annotations

from typing import Any

from app.monitor.metrics import metrics


class EventMonitor:
    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        try:
            from app.harness.event_manager.event_manager import event_manager

            return event_manager.recent(limit)
        except Exception:
            return []

    def trace(self, correlation_id: str) -> list[dict[str, Any]]:
        try:
            from app.harness.event_manager.event_bus import event_bus

            return event_bus.history(500, correlation_id=correlation_id)
        except Exception:
            return []

    def stats(self) -> dict[str, Any]:
        event_stats = metrics.snapshot()["events"]
        try:
            from app.harness.event_manager.event_manager import event_manager

            bus_stats = event_manager.stats()
            event_stats = {**event_stats, **bus_stats}
        except Exception:
            pass
        return event_stats


event_monitor = EventMonitor()
