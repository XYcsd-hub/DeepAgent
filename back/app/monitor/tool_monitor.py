"""工具调用监控。"""

from __future__ import annotations

from typing import Any

from app.monitor.metrics import metrics


class ToolMonitor:
    def stats(self) -> dict[str, Any]:
        registered: list[dict[str, Any]] = []
        try:
            from app.harness.tool_manager.tool_manager import tool_manager

            registered = tool_manager.list_tools("admin")
        except Exception:
            registered = []
        tool_metrics = metrics.snapshot()["tools"]
        return {
            "registered": len(registered),
            "tools": registered,
            **tool_metrics,
        }


tool_monitor = ToolMonitor()
