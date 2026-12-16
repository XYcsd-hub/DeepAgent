"""Agent 运行状态监控模块。

聚合 Agent 生命周期管理器与运行时状态，提供统一的监控快照：
1. 生命周期快照：从 ``lifecycle_manager`` 获取各 Agent 状态。
2. 运行时状态：从 ``agent_runtime`` 获取运行时整体状态。
3. 运行计数：统计处于 running 状态的 Agent 数量；依赖不可用时安全降级。

核心流程：
1. 生命周期快照（lifecycle_manager.snapshot）
读取各 Agent 状态
导入 lifecycle_manager 并调用 snapshot() 获取 Agent 列表与数量，异常时降级为空的 {"agents": [], "count": 0}。

2. 运行时状态（agent_runtime.status）
读取运行时整体状态
导入 agent_runtime 并调用 status() 获取运行时状态，异常时返回 {"status": "unknown"}。

3. 状态聚合（AgentMonitor.snapshot）
生成监控快照
合并 runtime、lifecycle、agents 字段，并统计 state 为 running 的 Agent 数量作为 running 字段返回。

4. 单例导出（agent_monitor）
提供全局实例
模块底部创建 AgentMonitor 全局单例 agent_monitor 供监控接口复用。
"""

from __future__ import annotations

from typing import Any


# Agent 监控器
class AgentMonitor:
    # ---- 生成 Agent 运行状态快照
    def snapshot(self) -> dict[str, Any]:
        lifecycle: Any = {}
        runtime: Any = {}
        try:
            from app.harness.lifecycle.lifecycle_manager import lifecycle_manager

            lifecycle = lifecycle_manager.snapshot()
        except Exception:
            # 生命周期模块不可用时返回空结构，避免影响监控接口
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


# 全局单例
agent_monitor = AgentMonitor()
