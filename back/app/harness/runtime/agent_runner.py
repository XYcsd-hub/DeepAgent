"""
Agent 执行入口：把用户消息转发给主控 Agent，并统一兜底与埋点。

核心功能：
1. 延迟导入 ``app.agents.supervisor.supervisor_agent.get_supervisor_agent()``，
   避免 Harness 与 Agent 层循环导入；
2. 通过 ``task_scheduler`` 做并发限流与超时控制，并支持按名称路由到专业子 Agent；
3. 生命周期 / 状态 / 记忆 / 指标均为“尽力而为”，任何依赖异常不影响回答；
4. 主控不可用时返回结构化中文兜底回复，保证对话流程可用；
5. 提供同步 run() 与流式 stream() 两种执行方式，并输出统一的结果结构。

核心流程：
1. 构造执行上下文（ExecutionContext）
登记任务基础信息
生成 task_no 并创建 ExecutionContext，写入 session_id、agent_name 与含 customer_id/message 的 metadata，调用 _on_start 发布事件并同步生命周期与状态。

2. 获取主控或子 Agent（_get_supervisor / get_subagent）
选择执行目标
主控路径延迟导入并缓存 supervisor；agent_name 非 supervisor 时通过 get_subagent 路由到专业子 Agent，未找到抛出 LookupError。

3. 调度执行（task_scheduler.run / AgentRunner.run）
在限流与超时内运行
通过 task_scheduler.run 在并发与超时限制内调用 supervisor.run 或 subagent.handle，并用 _normalize 补齐结果字段；异常时记录失败并返回 _fallback 中文兜底。

4. 流式输出（AgentRunner.stream）
逐条产出 SSE 分片
子 Agent 结果包装为 message 与 done 事件，主控调用 supervisor.stream 经 _normalize_chunk 规范化；异常时产出 error 与 done，未结束时补发空 done。

5. 埋点与收尾（_record_metrics / _on_finish / stats）
记录指标与状态
finally 中累加运行次数、记录耗时与状态，_on_finish 回写生命周期、状态并发布 AGENT_MESSAGE 事件。
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from app.core.constants import EventType, LifecycleState, TaskStatus
from app.harness.runtime.execution_context import ExecutionContext
from app.harness.runtime.task_scheduler import task_scheduler

logger = logging.getLogger(__name__)


# 获取当前 UTC ISO 时间字符串
def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


# 主控 Agent 的运行封装
class AgentRunner:
    """主控 Agent 的运行封装（跨模块唯一入口）。"""

    # ---- 初始化锁、主控缓存与运行计数
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._supervisor: Any | None = None
        self._runs = 0
        self._failures = 0
        self._last_error: str | None = None

    # ------------------------------------------------------------------ 依赖
    # 延迟获取主控 Agent 单例（避免循环导入）
    def _get_supervisor(self) -> Any:
        """延迟获取主控 Agent 单例。"""
        with self._lock:
            if self._supervisor is not None:
                return self._supervisor
        from app.agents.supervisor.supervisor_agent import get_supervisor_agent

        supervisor = get_supervisor_agent()
        with self._lock:
            self._supervisor = supervisor
        return supervisor

    # 清除缓存的主控实例
    def invalidate(self) -> None:
        """清除缓存的主控实例（配置变更后调用）。"""
        with self._lock:
            self._supervisor = None

    # ------------------------------------------------------------------ 同步
    # 执行一次完整对话并返回标准化结果
    async def run(
        self,
        message: str,
        *,
        session_id: str,
        customer_id: int | None = None,
        task_no: str | None = None,
        context: dict[str, Any] | None = None,
        agent_name: str = "supervisor",
    ) -> dict[str, Any]:
        """执行一次完整对话，返回结果（失败时返回兜底结果）。

        ``agent_name`` 不是 ``supervisor`` 时按名称路由到专业子 Agent。
        """
        started = time.perf_counter()
        # 生成默认任务编号并构造本次执行上下文
        task_no = str(task_no or f"task-{uuid.uuid4().hex[:12]}")
        session_id = str(session_id or "")
        agent_name = str(agent_name or "supervisor")
        run_context = ExecutionContext(
            task_no=task_no,
            session_id=session_id,
            agent_name=agent_name,
            metadata={
                "customer_id": customer_id,
                "message": str(message or "")[:200],
                **(context or {}),
            },
        )
        self._on_start(run_context)
        status = TaskStatus.FAILED
        try:
            # 非 supervisor 时按名称路由到专业子 Agent
            if agent_name != "supervisor":
                from app.agents.subagents import get_subagent

                subagent = get_subagent(agent_name)
                if subagent is None:
                    raise LookupError(f"未找到子 Agent: {agent_name}")
                sub_context = {
                    **dict(context or {}),
                    "session_id": session_id,
                    "customer_id": customer_id,
                    "task_no": task_no,
                    "run_id": task_no,
                    "actor": (context or {}).get("actor") or session_id,
                }
                raw = await task_scheduler.run(
                    task_no, lambda: subagent.handle(message, sub_context)
                )
            else:
                supervisor = self._get_supervisor()
                raw = await task_scheduler.run(
                    task_no,
                    lambda: supervisor.run(
                        message,
                        session_id=session_id,
                        customer_id=customer_id,
                        task_no=task_no,
                        context=dict(context or {}),
                    ),
                )
            result = self._normalize(raw, run_context)
            status = TaskStatus.SUCCEEDED
            return result
        except Exception as exc:  # pragma: no cover - 依赖 Agent 层实现
            logger.warning("Agent 执行失败，返回兜底结果: %s", exc)
            with self._lock:
                self._failures += 1
                self._last_error = str(exc)
            return self._fallback(run_context, error=str(exc))
        finally:
            # 无论成功失败都记录耗时、调用次数与结束状态
            elapsed = (time.perf_counter() - started) * 1000
            with self._lock:
                self._runs += 1
            self._record_metrics(status, elapsed)
            self._on_finish(run_context, status)

    # ------------------------------------------------------------------ 流式
    # 流式执行对话，逐条产出 SSE 结构字典
    async def stream(
        self,
        message: str,
        *,
        session_id: str,
        customer_id: int | None = None,
        task_no: str | None = None,
        context: dict[str, Any] | None = None,
        agent_name: str = "supervisor",
    ) -> AsyncIterator[dict[str, Any]]:
        """流式执行对话，逐条产出 SSE 结构字典。

        ``agent_name`` 不是 ``supervisor`` 时执行子 Agent，并包装为
        ``message`` + ``done`` 两个事件。
        """
        started = time.perf_counter()
        task_no = str(task_no or f"task-{uuid.uuid4().hex[:12]}")
        session_id = str(session_id or "")
        agent_name = str(agent_name or "supervisor")
        run_context = ExecutionContext(
            task_no=task_no,
            session_id=session_id,
            agent_name=agent_name,
            metadata={
                "customer_id": customer_id,
                "message": str(message or "")[:200],
                "stream": True,
                **(context or {}),
            },
        )
        self._on_start(run_context)
        status = TaskStatus.FAILED
        # 标记是否已经产出 done 事件，避免 finally 后重复补发
        finished = False
        try:
            if agent_name != "supervisor":
                from app.agents.subagents import get_subagent

                subagent = get_subagent(agent_name)
                if subagent is None:
                    raise LookupError(f"未找到子 Agent: {agent_name}")
                sub_context = {
                    **dict(context or {}),
                    "session_id": session_id,
                    "customer_id": customer_id,
                    "task_no": task_no,
                    "run_id": task_no,
                    "actor": (context or {}).get("actor") or session_id,
                }
                raw = await task_scheduler.run(
                    task_no, lambda: subagent.handle(message, sub_context)
                )
                result = self._normalize(raw, run_context)
                answer = str(result.get("answer") or "")
                # 子 Agent 结果包装为 message（有回答时）+ done 两个事件
                if answer:
                    yield {
                        "type": "message",
                        "data": {"content": answer},
                        "timestamp": _utcnow_iso(),
                    }
                yield {
                    "type": "done",
                    "data": {
                        "answer": answer,
                        "data": result.get("data"),
                        "tool_calls": result.get("tool_calls") or [],
                        "task_no": task_no,
                        "session_id": session_id,
                    },
                    "timestamp": _utcnow_iso(),
                }
                finished = True
            else:
                supervisor = self._get_supervisor()
                async for chunk in supervisor.stream(
                    message,
                    session_id=session_id,
                    customer_id=customer_id,
                    task_no=task_no,
                    context=dict(context or {}),
                ):
                    payload = self._normalize_chunk(chunk)
                    if payload.get("type") == "done":
                        finished = True
                    yield payload
            status = TaskStatus.SUCCEEDED
        except Exception as exc:  # pragma: no cover - 依赖 Agent 层实现
            logger.warning("Agent 流式执行失败: %s", exc)
            with self._lock:
                self._failures += 1
                self._last_error = str(exc)
            fallback = self._fallback(run_context, error=str(exc))
            yield {
                "type": "error",
                "data": {"message": f"智能客服执行异常：{exc}"},
                "timestamp": _utcnow_iso(),
            }
            yield {
                "type": "done",
                "data": fallback,
                "timestamp": _utcnow_iso(),
            }
            finished = True
        finally:
            elapsed = (time.perf_counter() - started) * 1000
            with self._lock:
                self._runs += 1
            self._record_metrics(status, elapsed)
            self._on_finish(run_context, status)

        # 若上游流未主动以 done 结束，则补发一个空 done 事件
        if not finished:
            yield {
                "type": "done",
                "data": {
                    "answer": "",
                    "session_id": session_id,
                    "task_no": task_no,
                    "elapsed_ms": run_context.elapsed_ms(),
                },
                "timestamp": _utcnow_iso(),
            }

    # ------------------------------------------------------------------ 结果
    # 规范化返回结果，补齐契约要求的全部字段
    @staticmethod
    def _normalize(raw: Any, context: ExecutionContext) -> dict[str, Any]:
        """确保返回结构包含契约要求的全部字段。"""
        result = dict(raw) if isinstance(raw, dict) else {"answer": str(raw or "")}
        if not result.get("answer"):
            # 子 Agent 返回 summary/data 结构，统一映射为 answer
            result["answer"] = str(result.get("summary") or "")
        result.setdefault("intent", "unknown")
        plan = result.get("plan")
        result["plan"] = plan if isinstance(plan, list) else []
        tool_calls = result.get("tool_calls")
        result["tool_calls"] = tool_calls if isinstance(tool_calls, list) else []
        result["session_id"] = result.get("session_id") or context.session_id
        result["task_no"] = result.get("task_no") or context.task_no
        result["elapsed_ms"] = result.get("elapsed_ms") or context.elapsed_ms()
        return result

    # 规范化流式分片为标准 SSE 字典
    @staticmethod
    def _normalize_chunk(chunk: Any) -> dict[str, Any]:
        """规范化流式分片。"""
        if isinstance(chunk, dict):
            payload = dict(chunk)
            payload.setdefault("type", "message")
            payload.setdefault("data", {})
            payload.setdefault("timestamp", _utcnow_iso())
            return payload
        return {
            "type": "message",
            "data": {"content": str(chunk or "")},
            "timestamp": _utcnow_iso(),
        }

    # 构造主控异常时的结构化中文兜底回复
    @staticmethod
    def _fallback(context: ExecutionContext, *, error: str | None = None) -> dict[str, Any]:
        """主控异常时的结构化中文兜底回复。"""
        answer = (
            "抱歉，智能客服当前无法完成本次处理，已为您记录该请求。\n"
            "您可以稍后重试，或联系人工客服（400-800-1234）继续处理；"
            "如需查看订单/退款进度，也可在「我的订单」中自助查询。"
        )
        result: dict[str, Any] = {
            "answer": answer,
            "intent": "unknown",
            "plan": [],
            "tool_calls": [],
            "session_id": context.session_id,
            "task_no": context.task_no,
            "elapsed_ms": context.elapsed_ms(),
            "fallback": True,
        }
        if error:
            result["error"] = error
        return result

    # ------------------------------------------------------------------ 埋点
    # 记录任务指标
    def _record_metrics(self, status: str, elapsed_ms: float) -> None:
        """记录任务指标（monitor 不可用时静默）。"""
        try:
            from app.monitor.metrics import metrics

            metrics.record_task(status, elapsed_ms)
        except Exception:  # pragma: no cover
            pass

    # 任务开始钩子：发布事件并同步生命周期/状态
    def _on_start(self, context: ExecutionContext) -> None:
        """任务开始：发布事件并同步生命周期/状态。"""
        try:
            from app.harness.event_manager.event_manager import event_manager

            event_manager.publish(
                EventType.AGENT_THINKING,
                {
                    "task_no": context.task_no,
                    "message": "正在理解您的问题并制定处理计划…",
                },
                source="agent_runner",
                correlation_id=context.task_no,
                session_id=context.session_id,
            )
        except Exception:  # pragma: no cover
            pass
        try:
            from app.harness.lifecycle.lifecycle_manager import lifecycle_manager

            self._ensure_lifecycle_ready()
            lifecycle_manager.transition(
                "supervisor",
                LifecycleState.RUNNING,
                detail=f"处理任务 {context.task_no}",
            )
        except Exception as exc:  # pragma: no cover - 生命周期可选
            logger.debug("同步生命周期失败: %s", exc)
        try:
            from app.harness.state_manager.state_manager import state_manager

            if state_manager.get("supervisor") is None:
                state_manager.create(
                    "supervisor", session_id=context.session_id, initial={}
                )
            state_manager.update(
                "supervisor",
                status=TaskStatus.RUNNING,
                task_no=context.task_no,
                session_id=context.session_id,
                last_message=context.metadata.get("message"),
            )
        except Exception as exc:  # pragma: no cover - 状态可选
            logger.debug("同步状态失败: %s", exc)

    # 确保 supervisor 生命周期处于可进入 running 的状态
    @staticmethod
    def _ensure_lifecycle_ready() -> None:
        """确保 supervisor 生命周期处于可进入 running 的状态。

        合法流转：created → initializing → ready → running；
        失败后从 failed → initializing → ready 恢复；空闲态使用 paused。
        """
        from app.harness.lifecycle.lifecycle_manager import lifecycle_manager

        record = lifecycle_manager.get("supervisor")
        if record is None:
            lifecycle_manager.register("supervisor", initial=LifecycleState.READY)
            return
        state = record.get("state")
        if state == LifecycleState.FAILED:
            lifecycle_manager.transition(
                "supervisor", LifecycleState.INITIALIZING, detail="从失败状态恢复"
            )
            lifecycle_manager.transition(
                "supervisor", LifecycleState.READY, detail="恢复就绪"
            )

    # 任务结束钩子：回写生命周期、状态并发布事件
    def _on_finish(self, context: ExecutionContext, status: str) -> None:
        """任务结束：回写生命周期与状态。"""
        target = (
            LifecycleState.PAUSED
            if status == TaskStatus.SUCCEEDED
            else LifecycleState.FAILED
        )
        try:
            from app.harness.lifecycle.lifecycle_manager import lifecycle_manager

            lifecycle_manager.transition(
                "supervisor", target, detail=f"任务 {context.task_no} {status}"
            )
        except Exception as exc:  # pragma: no cover
            logger.debug("回写生命周期失败: %s", exc)
        try:
            from app.harness.state_manager.state_manager import state_manager

            state_manager.update(
                "supervisor",
                status=status,
                last_task_no=context.task_no,
                elapsed_ms=context.elapsed_ms(),
            )
        except Exception as exc:  # pragma: no cover
            logger.debug("回写状态失败: %s", exc)
        try:
            from app.harness.event_manager.event_manager import event_manager

            event_manager.publish(
                EventType.AGENT_MESSAGE,
                {
                    "task_no": context.task_no,
                    "status": status,
                    "elapsed_ms": context.elapsed_ms(),
                },
                source="agent_runner",
                correlation_id=context.task_no,
                session_id=context.session_id,
            )
        except Exception:  # pragma: no cover
            pass

    # ------------------------------------------------------------------ 统计
    # 获取执行器运行统计
    def stats(self) -> dict[str, Any]:
        """运行统计。"""
        with self._lock:
            return {
                "runs": self._runs,
                "failures": self._failures,
                "supervisor_cached": self._supervisor is not None,
                "last_error": self._last_error,
            }


# 全局单例：其它模块直接 ``from app.harness.runtime.agent_runner import agent_runner``
agent_runner = AgentRunner()
