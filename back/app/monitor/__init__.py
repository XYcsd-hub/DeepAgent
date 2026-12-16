"""系统监控包：任务 / Agent / 工具 / 事件 / 日志 / 性能指标。

对外提供各类监控器单例与指标收集器，负责把运行时状态暴露给管理接口：
1. ``MetricsCollector`` / ``metrics``：进程内线程安全的任务、工具、事件指标统计。
2. ``TaskMonitor`` / ``task_monitor``：任务调度器运行状态与指标汇总。
3. ``AgentMonitor`` / ``agent_monitor``：Agent 生命周期与运行时快照。
4. ``ToolMonitor`` / ``tool_monitor``：工具注册列表与调用统计。
5. ``EventMonitor`` / ``event_monitor``：事件历史查询、链路追踪与统计。
6. ``LogMonitor`` / ``log_monitor``：读取并解析执行日志文件尾部。

.. deprecated::
    ``agent_monitor`` / ``event_monitor`` / ``task_monitor`` / ``tool_monitor``
    目前供外部脚本或后续接入使用；``monitor_service`` 主要直接查询
    ``agent_runs`` / ``agent_events`` / ``tool_execution_logs``。
    保留导出以避免破坏既有引用，新增代码请优先使用 ``monitor_service``。

核心流程：
1. 指标收集（MetricsCollector / metrics）
统计核心运行数据
MetricsCollector 在进程内线程安全地记录任务状态与耗时、工具调用结果与事件类型，通过 snapshot 输出指标快照。

2. 任务监控（TaskMonitor / task_monitor）
汇总任务调度状态
TaskMonitor 从 task_scheduler 获取运行中任务列表与调度器快照，并与 metrics 中的任务指标合并输出。

3. Agent 与工具监控（AgentMonitor / ToolMonitor）
获取 Agent 与工具状态
AgentMonitor 聚合 lifecycle_manager 与 agent_runtime 状态，ToolMonitor 汇总 tool_manager 注册工具与调用统计。

4. 事件与日志监控（EventMonitor / LogMonitor）
查询事件链路与日志
EventMonitor 提供最近事件、correlation_id 链路追踪与事件统计，LogMonitor 读取并解析 logs/app.log 尾部日志。

5. 包级导出（__all__）
暴露监控器单例
统一导出 metrics、task_monitor、agent_monitor、tool_monitor、event_monitor、log_monitor 及对应类。
"""

from app.monitor.agent_monitor import AgentMonitor, agent_monitor
from app.monitor.event_monitor import EventMonitor, event_monitor
from app.monitor.log_monitor import LogMonitor, log_monitor
from app.monitor.metrics import MetricsCollector, metrics
from app.monitor.task_monitor import TaskMonitor, task_monitor
from app.monitor.tool_monitor import ToolMonitor, tool_monitor

__all__ = [
    "metrics",
    "MetricsCollector",
    "task_monitor",
    "TaskMonitor",
    "agent_monitor",
    "AgentMonitor",
    "tool_monitor",
    "ToolMonitor",
    "event_monitor",
    "EventMonitor",
    "log_monitor",
    "LogMonitor",
]
