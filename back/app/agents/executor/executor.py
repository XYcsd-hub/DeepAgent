"""
Deep Agent / Harness 项目中的任务执行器（Executor），主要作用是：

接收 Planner 制定的任务计划，按照步骤之间的依赖关系调度子 Agent，支持并行执行，并记录每个步骤的执行状态、结果和耗时。
核心流程：
1. 执行环境初始化（__init__ / execute）
初始化执行上下文、步骤超时时间和执行跟踪器，为任务执行做好准备。

2. 任务分层调度（execute）
根据 Plan 中的步骤依赖关系进行分层，同一层无依赖的任务并发执行，不同层按顺序执行。

3. 子 Agent 执行（_run_step）
根据计划获取对应的子 Agent，构造执行上下文，调用 agent.handle() 完成具体任务。

4. 异常处理与状态更新（_run_step / _transition）
捕获步骤执行异常和超时，记录成功或失败状态，并同步子 Agent 生命周期。

5. 事件推送（_emit）
通过事件回调推送步骤执行状态和失败信息，供前端实时展示执行进度。

6. 执行结果汇总（execute）
汇总步骤结果、工具调用记录、执行状态和耗时，形成统一结果返回给上层。
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

from app.agents.executor.execution_tracker import ExecutionTracker
from app.agents.planner.plan_schema import Plan, PlanStep
from app.core.config import settings

logger = logging.getLogger(__name__)

Emit = Callable[[str, dict[str, Any]], None]


class Executor:
    """计划执行器：调用子 Agent 完成每个步骤，并记录执行进度。"""

    # ------------------------------------------------------------------ 初始化
    def __init__(self, step_timeout: float | None = None) -> None:
        self.step_timeout = float(
            step_timeout or min(120, int(getattr(settings, "task_timeout_seconds", 300) or 300))
        )

    # ------------------------------------------------------------------ 执行计划
    async def execute(
        self,
        plan: Plan,
        query: str,
        context: dict[str, Any] | None = None,
        emit: Emit | None = None,
    ) -> dict[str, Any]:
        """按计划执行所有步骤，返回结果与工具调用汇总。"""
        context = dict(context or {})
        context["emit"] = emit
        context.setdefault("tool_cache", {})
        tracker = ExecutionTracker(task_no=str(context.get("task_no") or ""))
        started = time.perf_counter()
        step_results: list[dict[str, Any]] = []

        for level in plan.levels():
            if len(level) == 1:
                step_result = await self._run_step(level[0], query, context, tracker, emit)
            else:
                outcomes = await asyncio.gather(
                    *(self._run_step(step, query, context, tracker, emit) for step in level),
                    return_exceptions=False,
                )
                step_result = list(outcomes)
            results = step_result if isinstance(step_result, list) else [step_result]
            for result in results:
                step_results.append(result)

        tool_calls = [
            call
            for result in step_results
            for call in (result.get("tool_calls") or [])
            if not call.get("cached")
        ]
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "intent": plan.intent,
            "plan": plan.to_dict(),
            "steps": tracker.plan_status(plan),
            "results": step_results,
            "tool_calls": tool_calls,
            "tracker": tracker.summary(),
            "elapsed_ms": elapsed_ms,
        }

    # ------------------------------------------------------------------ 运行步骤
    async def _run_step(
        self,
        step: PlanStep,
        query: str,
        context: dict[str, Any],
        tracker: ExecutionTracker,
        emit: Emit | None,
    ) -> dict[str, Any]:
        """执行单个步骤（任何异常都转换为失败结果）。"""
        tracker.start_step(step)
        step.status = "running"
        started = time.perf_counter()
        self._transition(
            step.agent, "running", f"执行步骤 {step.step}: {step.title}"
        )
        self._emit(
            emit,
            "thinking",
            {
                "stage": "step_start",
                "step": step.step,
                "title": step.title,
                "agent": step.agent,
                "message": f"开始执行步骤 {step.step}：{step.title}",
            },
        )
        try:
            agent = self._get_agent(step.agent)
            if agent is None:
                raise LookupError(f"未找到子 Agent: {step.agent}")
            step_context = {
                **context,
                "step": step.to_dict(),
                "step_tools": list(step.tools),
                "allowed_tools": (context.get("agent_config") or {}).get("tools") or [],
                "emit": emit,
            }
            result = await asyncio.wait_for(
                agent.handle(query, step_context), timeout=self.step_timeout
            )
            result = result if isinstance(result, dict) else {"summary": str(result)}
            tool_calls = list(result.get("tool_calls") or [])
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            tracker.finish_step(
                step.step, success=True, tool_count=len(tool_calls)
            )
            step.status = "success"
            self._transition(step.agent, "paused", f"步骤 {step.step} 完成")
            logger.info(
                "步骤完成 %s(%s) tools=%s %.0fms",
                step.step,
                step.agent,
                len(tool_calls),
                duration_ms,
            )
            return {
                "step": step.step,
                "title": step.title,
                "agent": step.agent,
                "status": "success",
                "summary": str(result.get("summary") or ""),
                "data": result.get("data") or {},
                "tool_calls": tool_calls,
                "duration_ms": duration_ms,
            }
        except asyncio.TimeoutError:
            error = f"步骤执行超时（>{self.step_timeout:.0f}s）"
            logger.warning("步骤超时: %s", step.title)
        except Exception as exc:  # noqa: BLE001 - 单个步骤失败不影响整体
            error = f"步骤执行失败: {exc}"
            logger.warning("步骤执行异常(%s): %s", step.title, exc)

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        tracker.finish_step(step.step, success=False, error=error)
        step.status = "failed"
        self._transition(step.agent, "failed", error)
        self._emit(
            emit,
            "thinking",
            {
                "stage": "step_end",
                "step": step.step,
                "title": step.title,
                "agent": step.agent,
                "status": "failed",
                "message": error,
            },
        )
        return {
            "step": step.step,
            "title": step.title,
            "agent": step.agent,
            "status": "failed",
            "summary": error,
            "data": {},
            "tool_calls": [],
            "error": error,
            "duration_ms": duration_ms,
        }

    # ------------------------------------------------------------------ 辅助方法
    @staticmethod
    def _transition(agent_name: str, target: str, detail: str) -> None:
        """同步子 Agent 生命周期（失败忽略，不影响业务执行）。"""
        try:
            from app.harness.lifecycle.lifecycle_manager import lifecycle_manager

            record = lifecycle_manager.get(agent_name)
            if record is None:
                lifecycle_manager.register(agent_name, initial="ready")
            else:
                state = record.get("state")
                if state == "failed":
                    lifecycle_manager.transition(
                        agent_name, "initializing", detail="从失败状态恢复"
                    )
                    lifecycle_manager.transition(
                        agent_name, "ready", detail="恢复就绪"
                    )
            lifecycle_manager.transition(agent_name, target, detail=detail)
        except Exception as exc:  # pragma: no cover - 生命周期可选
            logger.debug("同步生命周期失败(%s): %s", agent_name, exc)

    # ------------------------------------------------------------------ 获取子 Agent
    @staticmethod
    def _get_agent(name: str) -> Any | None:
        try:
            from app.agents.subagents import get_subagent

            return get_subagent(name)
        except Exception as exc:  # pragma: no cover
            logger.warning("获取子 Agent 失败(%s): %s", name, exc)
            return None

    # ------------------------------------------------------------------ 推送事件
    @staticmethod
    def _emit(emit: Emit | None, event_type: str, data: dict[str, Any]) -> None:
        """安全地推送流式事件。"""
        if emit is None:
            return
        try:
            emit(event_type, data)
        except Exception as exc:  # pragma: no cover
            logger.debug("事件推送失败: %s", exc)


executor = Executor()

__all__ = ["Executor", "executor"]
