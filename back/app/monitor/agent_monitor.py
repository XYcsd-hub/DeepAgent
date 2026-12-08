"""Agent 运行状态监控。"""

from __future__ import annotations

from typing import Any


class AgentMonitor:
    def snapshot(self) -> dict[str, Any]:
        lifecycle: Any = {}
        runtime: Any = {}
        try:
            from app.harness.lifecycle.lifecycle_manager import lifecycle_manager

            lifecycle = lifecycle_manager.snapshot()
        except Exception:
            lifecycle = {"agents": [], "count": 0}
        try:
            from app.harness.runtime.runtime import agent_runtime

            runtime = agent_runtime.status()
        except Exception:
            runtime = {"status": "unknown"}

        agents = lifecycle.get("agents", []) if isinstance(lifecycle, dict) else []
        return {
            "runtime": runtime,
            "lifecycle": lifecycle,
            "agents": agents,
            "running": len([item for item in agents if item.get("state") == "running"]),
        }


agent_monitor = AgentMonitor()
