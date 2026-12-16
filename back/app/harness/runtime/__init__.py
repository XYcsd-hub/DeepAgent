"""
运行时子包：运行参数、执行上下文、任务调度、Agent 执行入口与运行时快照。

核心模块：
1. 运行参数 RuntimeConfig：并发度、任务超时以及记忆/RAG 开关。
2. 执行上下文 ExecutionContext：单次任务运行的会话、元数据与过程事件。
3. 任务调度 TaskScheduler：信号量限流、超时控制、取消与状态快照。
4. Agent 执行入口 AgentRunner：主控/子 Agent 的统一同步与流式入口。
5. Agent 运行时 AgentRuntime：汇总各子系统状态并提供整体快照与健康检查。

工作流程：AgentRuntime 读取 RuntimeConfig -> AgentRunner 创建 ExecutionContext
-> TaskScheduler 在并发与超时限制内调度执行 -> 回写生命周期/状态/事件并输出结果。

核心流程：
1. 运行参数导入（RuntimeConfig / runtime_config）
导出运行时配置
从 runtime_config 导入 RuntimeConfig 类与全局实例 runtime_config。

2. 执行上下文导入（ExecutionContext）
导出任务上下文
从 execution_context 导入 ExecutionContext，用于承载单次任务会话与元数据。

3. 调度器导入（TaskScheduler / task_scheduler）
导出任务调度能力
从 task_scheduler 导入并发调度器类与全局单例。

4. 执行入口导入（AgentRunner / agent_runner）
导出 Agent 执行入口
从 agent_runner 导入同步/流式执行入口与全局单例。

5. 运行时汇总导入（AgentRuntime / agent_runtime）
导出运行时观测入口
从 runtime 导入 AgentRuntime 与全局单例 agent_runtime，并通过 __all__ 声明对外导出符号。
"""

# 对外导出运行时配置、执行上下文、调度器、执行入口与运行时单例
from app.harness.runtime.agent_runner import AgentRunner, agent_runner
from app.harness.runtime.execution_context import ExecutionContext
from app.harness.runtime.runtime import AgentRuntime, agent_runtime
from app.harness.runtime.runtime_config import RuntimeConfig, runtime_config
from app.harness.runtime.task_scheduler import TaskScheduler, task_scheduler

__all__ = [
    "RuntimeConfig",
    "runtime_config",
    "ExecutionContext",
    "TaskScheduler",
    "task_scheduler",
    "AgentRunner",
    "agent_runner",
    "AgentRuntime",
    "agent_runtime",
]
