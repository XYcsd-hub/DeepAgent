"""工具调用监控模块。

汇总工具注册情况与调用指标：
1. 注册工具列表：从 ``tool_manager`` 获取当前已注册的工具。
2. 调用指标：合并进程内工具调用次数、成功/失败数与平均耗时统计。

核心流程：
1. 工具注册查询（tool_manager.list_tools）
获取已注册工具
导入 tool_manager 并调用 list_tools("admin") 获取注册工具列表，异常时降级为空列表。

2. 调用统计合并（ToolMonitor.stats）
汇总工具监控数据
读取 metrics.snapshot()["tools"] 中的调用统计，与注册数量 registered、工具列表 tools 合并后返回。

3. 单例导出（tool_monitor）
提供全局实例
模块底部创建 ToolMonitor 全局单例 tool_monitor 供监控接口使用。
"""

from __future__ import annotations

from typing import Any

from app.monitor.metrics import metrics


# 工具监控器
class ToolMonitor:
    # ---- 获取工具注册与调用统计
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


# 全局单例
tool_monitor = ToolMonitor()
