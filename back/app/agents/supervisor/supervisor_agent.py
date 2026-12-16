"""主控 Agent：意图识别 → 任务规划 → 子 Agent 调度 → 结果反思 → 生成中文答复。

实现了六个核心功能：
1. 上下文组装：合并系统提示词、记忆与最近历史，并写入本轮用户消息。
2. 意图识别：判断客户诉求属于订单、退款、物流、投诉、知识还是客户会员等业务意图。
3. 任务规划：调用规划器生成 2~4 步执行计划，并推送计划事件。
4. 子 Agent 调度：通过执行器按步骤调用专业子 Agent 与业务工具。
5. 结果反思：校验执行结果，必要时对有界重试只读步骤或转人工建单。
6. 答复生成：优先调用 LLM 组织答复，不可用时根据工具结果拼装中文回复并写入记忆。

对外提供：
- ``run``：一次性返回完整结果；
- ``stream``：异步生成器，按 ``thinking/plan/tool_call/tool_result/message/done/error``
  顺序产出事件，内部与 ``run`` 共用同一套执行流程（工具只执行一次）。

核心流程：
1. 对外执行入口（run / stream）
统一消费执行事件
run 遍历 _run_events 收集 done 事件返回结果（异常时给出兜底结果），stream 直接逐条产出事件供前端展示。

2. 事件队列包装（_run_events）
异步执行主流程
生成 session_id 与 task_no，创建队列并通过 emit 写入带时间戳事件；后台 worker 运行 _execute_flow，异常转 error 事件，finally 写入结束标记。

3. 主流程编排（_execute_flow）
串联六阶段处理
依次组装上下文并写入用户消息、调用 planner.detect_intent 识别意图、planner.plan 生成计划、executor.execute 调度子 Agent、reflector.reflect 校验结果、_generate_answer 生成答复。

4. 有界重试（_retry_failed_steps）
补跑失败只读步骤
反思建议重试且尚未重试过时，筛选未成功且不含写工具的步骤组成新计划，交给 executor.execute 执行一次并重新反思。

5. 答复与转人工（_generate_answer / _compose_answer）
生成最终回复
优先调用 LLM 生成答复，不可用或 mock 模式时按工具结果拼装中文段落；反思建议或客户明确要求转人工时创建工单或提示人工联系方式。

6. 记忆与状态落库（_remember_user / _remember_assistant / _remember_long_term / _update_state）
持久化执行记录
写入用户与助手消息、摘要/长期/画像记忆，更新检查点与任务状态，并发布 task.started/progress/completed 等事件。
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from app.agents.context.context_manager import context_manager
from app.agents.executor.executor import Executor
from app.agents.executor.executor import executor as default_executor
from app.agents.planner.planner import Planner
from app.agents.planner.planner import planner as default_planner
from app.agents.prompts.customer_service_prompt import INTENT_LABELS, fallback_answer
from app.agents.reflection.reflection import Reflection
from app.agents.reflection.reflection import reflection as default_reflection
from app.agents.subagents import STATUS_LABELS
from app.agents.supervisor.supervisor_prompt import (
    THINKING_MESSAGES,
    build_supervisor_system_prompt,
)
from app.core.constants import EventType, MemoryScope, Roles
from app.harness.event_manager.event_manager import event_manager
from app.harness.memory_manager.memory_manager import memory_manager
from app.llm.llm_manager import llm_manager

logger = logging.getLogger(__name__)

# 流式队列的结束标记，用于通知消费端流程已全部结束
_SENTINEL = object()


# 获取当前 UTC 时间的 ISO 格式字符串
def utc_now_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


# 主控 Agent：协调意图识别、任务规划、子 Agent 执行、结果反思与答复生成
class SupervisorAgent:
    """主控 Agent（进程内单例）。"""

    # ------------------------------------------------------------------ 初始化
    # 初始化主控 Agent，未注入依赖时使用全局默认实例
    def __init__(
        self,
        planner: Planner | None = None,
        executor: Executor | None = None,
        reflector: Reflection | None = None,
    ) -> None:
        self.planner = planner or default_planner
        self.executor = executor or default_executor
        self.reflector = reflector or default_reflection
        self.context = context_manager

    # ================================================================== 对外
    # 一次性执行完整流程并返回最终结果（内部消费事件流）
    async def run(
        self,
        message: str,
        *,
        session_id: str,
        customer_id: int | None = None,
        task_no: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """执行完整流程并返回结果（含 answer / intent / plan / tool_calls 等）。"""
        final: dict[str, Any] | None = None
        error: str | None = None
        async for event in self._run_events(
            message,
            session_id=session_id,
            customer_id=customer_id,
            task_no=task_no,
            extra_context=context,
        ):
            if event.get("type") == "done":
                final = dict(event.get("data") or {})
            elif event.get("type") == "error":
                error = str((event.get("data") or {}).get("message") or "")
        if final is None:
            final = {
                "answer": fallback_answer("general"),
                "intent": "general",
                "plan": [],
                "tool_calls": [],
                "session_id": session_id,
                "task_no": task_no or "",
                "elapsed_ms": 0.0,
                "error": error,
            }
        return final

    # 流式执行：逐条产出事件，供前端实时展示处理过程
    async def stream(
        self,
        message: str,
        *,
        session_id: str,
        customer_id: int | None = None,
        task_no: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """流式执行：按顺序产出 ``{"type","data","timestamp"}`` 事件。"""
        async for event in self._run_events(
            message,
            session_id=session_id,
            customer_id=customer_id,
            task_no=task_no,
            extra_context=context,
        ):
            yield event

    # ================================================================== 内部
    # 把执行流程包装为异步事件队列，供 run 与 stream 共用
    async def _run_events(
        self,
        message: str,
        *,
        session_id: str,
        customer_id: int | None,
        task_no: str | None,
        extra_context: dict[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """把执行流程包装为事件队列，供 run/stream 共用。"""
        session_id = str(session_id or "") or f"sess-{uuid.uuid4().hex[:12]}"
        task_no = str(task_no or "") or (
            f"TASK{datetime.now().strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:4].upper()}"
        )
        queue: asyncio.Queue = asyncio.Queue()

        # 向事件队列写入事件，并同步把思考事件发布到事件总线
        def emit(event_type: str, data: dict[str, Any]) -> None:
            queue.put_nowait(
                {"type": event_type, "data": data, "timestamp": utc_now_iso()}
            )
            # 思考类事件同步发布到事件总线（agent.thinking）
            if event_type == "thinking":
                self._publish(
                    EventType.AGENT_THINKING,
                    {
                        "stage": data.get("stage"),
                        "message": data.get("message"),
                        "intent": data.get("intent"),
                        "step": data.get("step"),
                        "agent": data.get("agent"),
                        "task_no": task_no,
                    },
                    task_no=task_no,
                    session_id=session_id,
                )

        # 后台执行主流程，异常时转换为 error 事件并在 finally 中写入结束标记
        async def worker() -> None:
            try:
                await self._execute_flow(
                    message,
                    session_id=session_id,
                    customer_id=customer_id,
                    task_no=task_no,
                    emit=emit,
                    extra_context=extra_context,
                )
            except asyncio.CancelledError:  # pragma: no cover - 客户端断开
                raise
            except Exception as exc:  # pragma: no cover - 兜底
                logger.exception("Supervisor 执行异常: %s", exc)
                emit(
                    "error",
                    {"message": f"处理失败：{exc}", "stage": "supervisor"},
                )
            finally:
                queue.put_nowait(_SENTINEL)

        # 启动后台任务，并持续从队列读取事件产出给调用方
        task = asyncio.create_task(worker())
        try:
            while True:
                item = await queue.get()
                if item is _SENTINEL:
                    break
                yield item
        finally:
            if not task.done():
                task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    # ------------------------------------------------------------------ 主流程
    # 执行完整客服流程：上下文组装 → 意图识别 → 计划生成 → 子 Agent 执行 → 反思校验 → 答复生成
    async def _execute_flow(
        self,
        message: str,
        *,
        session_id: str,
        customer_id: int | None,
        task_no: str | None,
        emit: Any,
        extra_context: dict[str, Any] | None = None,
    ) -> None:
        started = time.perf_counter()
        session_id = str(session_id or "") or f"sess-{uuid.uuid4().hex[:12]}"
        task_no = str(task_no or "") or (
            f"TASK{datetime.now().strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:4].upper()}"
        )
        intent = "general"
        plan_public: list[dict[str, Any]] = []
        tool_calls: list[dict[str, Any]] = []

        try:
            emit(
                "thinking",
                {
                    "stage": "start",
                    "message": THINKING_MESSAGES["start"],
                    "task_no": task_no,
                    "session_id": session_id,
                    "customer_id": customer_id,
                },
            )
            self._publish(
                EventType.TASK_STARTED,
                {
                    "task_no": task_no,
                    "message": message[:500],
                    "customer_id": customer_id,
                },
                task_no=task_no,
                session_id=session_id,
            )

            # 1. 组装上下文（system + 记忆 + 最近历史），再写入本轮用户消息
            extra_context = dict(extra_context or {})
            history = extra_context.pop("history", None)
            role = str(extra_context.pop("role", None) or Roles.CUSTOMER)
            actor = extra_context.pop("actor", None)
            agent_context = self.context.build_context(
                session_id=session_id,
                customer_id=customer_id,
                query=message,
                history=history,
            )
            self._remember_user(session_id, message, customer_id, task_no)
            for key, value in extra_context.items():
                if key not in {"emit"} and value is not None:
                    agent_context[key] = value
            agent_context.update(
                {
                    "task_no": task_no,
                    "role": role,
                    "actor": actor,
                    "emit": emit,
                }
            )

            # 2. 意图识别
            intent = self.planner.detect_intent(message)
            agent_context["intent"] = intent
            emit(
                "thinking",
                {
                    "stage": "intent",
                    "intent": intent,
                    "intent_label": INTENT_LABELS.get(intent, intent),
                    "message": THINKING_MESSAGES["intent"].format(
                        intent=INTENT_LABELS.get(intent, intent)
                    ),
                },
            )

            self._update_phase_state(
                task_no, session_id, "intent", {"intent": intent}
            )

            # 3. 生成计划
            plan = await self.planner.plan(message, agent_context)
            intent = plan.intent
            agent_context["intent"] = intent
            plan_public = plan.public_steps()
            self._update_phase_state(
                task_no,
                session_id,
                "plan",
                {"intent": intent, "steps": len(plan_public), "plan_source": plan.source},
            )
            emit(
                "plan",
                {
                    "intent": intent,
                    "intent_label": INTENT_LABELS.get(intent, intent),
                    "summary": plan.summary,
                    "steps": plan_public,
                    "source": plan.source,
                    "skill": (agent_context.get("skill") or {}).get("name"),
                },
            )
            self._publish(
                EventType.TASK_PROGRESS,
                {
                    "phase": "plan",
                    "intent": intent,
                    "steps": plan_public,
                    "source": plan.source,
                },
                task_no=task_no,
                session_id=session_id,
            )
            emit(
                "thinking",
                {
                    "stage": "plan",
                    "message": THINKING_MESSAGES["plan"].format(count=len(plan_public)),
                },
            )

            # 4. 调度子 Agent 执行
            emit(
                "thinking",
                {
                    "stage": "execute",
                    "message": THINKING_MESSAGES["execute"],
                    "agents": plan.agents,
                },
            )
            execution = await self.executor.execute(plan, message, agent_context, emit)
            tool_calls = list(execution.get("tool_calls") or [])
            plan_public = list(execution.get("steps") or plan_public)
            self._update_phase_state(
                task_no,
                session_id,
                "execute",
                {
                    "intent": intent,
                    "tool_calls": len(tool_calls),
                    "agents": plan.agents,
                },
            )

            # 5. 反思校验
            emit("thinking", {"stage": "reflect", "message": THINKING_MESSAGES["reflect"]})
            reflection_result = self.reflector.reflect(
                query=message,
                intent=intent,
                plan=plan,
                results=execution.get("results") or [],
                tool_calls=tool_calls,
            )
            emit(
                "thinking",
                {
                    "stage": "reflected",
                    "valid": reflection_result.get("valid"),
                    "confidence": reflection_result.get("confidence"),
                    "issues": reflection_result.get("issues"),
                },
            )
            # 5.1 有界重试：模型判断需要补充时，只重跑失败的只读步骤一次
            if reflection_result.get("needs_retry") and not agent_context.get("retried"):
                retry_execution = await self._retry_failed_steps(
                    plan, message, agent_context, emit
                )
                if retry_execution:
                    tool_calls.extend(retry_execution.get("tool_calls") or [])
                    execution["results"] = list(execution.get("results") or []) + list(
                        retry_execution.get("results") or []
                    )
                    execution["steps"] = list(execution.get("steps") or []) + list(
                        retry_execution.get("steps") or []
                    )
                    plan_public = list(execution["steps"])
                    reflection_result = self.reflector.reflect(
                        query=message,
                        intent=intent,
                        plan=plan,
                        results=execution.get("results") or [],
                        tool_calls=tool_calls,
                    )
                    emit(
                        "thinking",
                        {
                            "stage": "reflected",
                            "valid": reflection_result.get("valid"),
                            "confidence": reflection_result.get("confidence"),
                            "issues": reflection_result.get("issues"),
                            "retried": True,
                        },
                    )
            self._update_phase_state(
                task_no,
                session_id,
                "reflect",
                {
                    "intent": intent,
                    "reflection_valid": reflection_result.get("valid"),
                    "confidence": reflection_result.get("confidence"),
                },
            )

            # 6. 生成最终答复（必要时转人工建单）
            emit("thinking", {"stage": "answer", "message": THINKING_MESSAGES["answer"]})
            answer = await self._generate_answer(
                message, agent_context, intent, tool_calls, reflection_result
            )
            # 判断是否需要转人工：反思建议转人工，或客户明确要求人工客服
            explicit_handoff = any(
                word in message for word in ("转人工", "人工客服", "找人工")
            )
            should_handoff = bool(
                reflection_result.get("needs_human") or explicit_handoff
            )
            handoff: dict[str, Any] | None = None
            if should_handoff:
                if customer_id is not None:
                    try:
                        from app.database.postgres.connection import session_scope
                        from app.services.handoff_service import HandoffService

                        with session_scope() as handoff_session:
                            ticket = HandoffService(
                                handoff_session
                            ).create_or_update_ticket(
                                customer_id=customer_id,
                                conversation_id=agent_context.get("conversation_id"),
                                query=message,
                                intent=intent,
                                issues=list(reflection_result.get("issues") or []),
                                requested_by=agent_context.get("actor"),
                            )
                        if ticket is not None:
                            handoff = {
                                "ticket_no": ticket.ticket_no,
                                "ticket_id": ticket.id,
                            }
                            answer = (
                                f"{answer}\n\n已为您创建工单 {ticket.ticket_no}，"
                                "人工客服会尽快处理。"
                            )
                    except Exception as exc:  # pragma: no cover - 建单降级
                        logger.warning("转人工建单失败: %s", exc)
                elif explicit_handoff:
                    answer = (
                        f"{answer}\n\n如需人工客服，请提供可联系的客户信息，"
                        "或拨打 400-800-1234。"
                    )
            emit(
                "message",
                {
                    "role": "assistant",
                    "content": answer,
                    "intent": intent,
                    "intent_label": INTENT_LABELS.get(intent, intent),
                },
            )
            self._remember_assistant(
                session_id, answer, intent, task_no, customer_id
            )
            self._remember_long_term(
                session_id, message, answer, intent, task_no, customer_id
            )
            self._publish(
                EventType.AGENT_MESSAGE,
                {
                    "role": "assistant",
                    "content": answer[:2000],
                    "intent": intent,
                    "task_no": task_no,
                },
                task_no=task_no,
                session_id=session_id,
            )

            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            done_data = {
                "answer": answer,
                "intent": intent,
                "intent_label": INTENT_LABELS.get(intent, intent),
                "plan": plan_public,
                "tool_calls": tool_calls,
                "task_no": task_no,
                "session_id": session_id,
                "elapsed_ms": elapsed_ms,
                "confidence": reflection_result.get("confidence"),
                "reflection": {
                    "valid": reflection_result.get("valid"),
                    "issues": reflection_result.get("issues"),
                },
                "agents": plan.agents,
                "plan_source": plan.source,
                "skill": (agent_context.get("skill") or {}).get("name"),
                "handoff": handoff,
                "tracker": execution.get("tracker"),
            }
            self._update_phase_state(
                task_no,
                session_id,
                "answer",
                {"intent": intent, "answer_length": len(answer)},
            )
            self._update_state(task_no, session_id, "succeeded", done_data, intent)
            self._publish(
                EventType.TASK_COMPLETED,
                {
                    "task_no": task_no,
                    "intent": intent,
                    "elapsed_ms": elapsed_ms,
                    "tool_calls": len(tool_calls),
                    "confidence": reflection_result.get("confidence"),
                },
                task_no=task_no,
                session_id=session_id,
            )
            emit("done", done_data)
        # 流程异常兜底：记录错误、更新任务状态，并返回友好提示与 done 事件
        except Exception as exc:  # noqa: BLE001 - 保证流以 done 结束
            logger.exception("客服流程执行失败: %s", exc)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            error_answer = (
                "非常抱歉，系统处理您的问题时出现异常。已记录该问题，"
                "您可以稍后重试，或回复「转人工」由人工客服继续处理。"
            )
            self._remember_assistant(session_id, error_answer, intent, task_no, customer_id)
            self._update_state(
                task_no, session_id, "failed", {"error": str(exc)}, intent
            )
            self._publish(
                EventType.TASK_FAILED,
                {"task_no": task_no, "error": str(exc), "intent": intent},
                task_no=task_no,
                session_id=session_id,
            )
            emit(
                "error",
                {"message": f"处理失败：{exc}", "stage": "execute", "task_no": task_no},
            )
            emit(
                "done",
                {
                    "answer": error_answer,
                    "intent": intent,
                    "plan": plan_public,
                    "tool_calls": tool_calls,
                    "task_no": task_no,
                    "session_id": session_id,
                    "elapsed_ms": elapsed_ms,
                    "error": str(exc),
                },
            )

    # ------------------------------------------------------------------ 回答
    # 生成最终答复：优先使用 LLM，不可用或 mock 模式时使用模板拼装
    async def _generate_answer(
        self,
        message: str,
        context: dict[str, Any],
        intent: str,
        tool_calls: list[dict[str, Any]],
        reflection_result: dict[str, Any],
    ) -> str:
        """优先调用 LLM 生成答复；不可用或 mock 模式时用工具结果拼装专业回复。"""
        provider = self._provider()
        if provider != "mock" and llm_manager.is_available():
            try:
                messages = self.context.build_answer_messages(
                    message,
                    context,
                    intent=intent,
                    tool_calls=tool_calls,
                    reflection=reflection_result,
                )
                answer = await llm_manager.achat(messages)
                if answer and len(answer.strip()) >= 10:
                    return answer.strip()
            except Exception as exc:  # pragma: no cover - 远程依赖
                logger.warning("LLM 生成回答失败，使用模板拼装: %s", exc)
        return self._compose_answer(message, intent, tool_calls, reflection_result)

    # 根据工具调用结果拼装专业中文客服回复（不依赖 LLM）
    def _compose_answer(
        self,
        message: str,
        intent: str,
        tool_calls: list[dict[str, Any]],
        reflection_result: dict[str, Any],
    ) -> str:
        """根据工具结果拼装专业中文客服回复（无需 LLM）。"""
        # 无任何成功工具调用时，使用对应意图的兜底话术并附上错误原因
        successful = [item for item in tool_calls if item.get("success")]
        if not successful:
            errors = "；".join(
                str(item.get("error")) for item in tool_calls if item.get("error")
            )
            base = fallback_answer(intent)
            if errors:
                base += f"\n（系统暂时无法获取业务数据：{errors}）"
            return base

        # 按工具名提取各类业务结果，用于后续拼接对应的回复段落
        order = self._data_of(tool_calls, "get_order")
        tracking = self._data_of(tool_calls, "get_tracking_info")
        eligibility = self._data_of(tool_calls, "check_refund_eligibility")
        created_refund = self._data_of(tool_calls, "create_refund")
        refund = self._data_of(tool_calls, "query_refund")
        analysis = self._data_of(tool_calls, "analyze_complaint")
        solution = self._data_of(tool_calls, "generate_solution")
        report = self._data_of(tool_calls, "report_logistics_issue")
        ticket = self._data_of(tool_calls, "create_ticket")
        updated_ticket = self._data_of(tool_calls, "update_ticket")
        closed_ticket = self._data_of(tool_calls, "close_ticket")
        cancelled = self._data_of(tool_calls, "cancel_order")
        modified = self._data_of(tool_calls, "modify_order")
        policy = self._data_of(tool_calls, "search_customer_policy")
        faq = self._data_of(tool_calls, "search_faq")
        customer = self._data_of(tool_calls, "get_customer_info")
        membership = self._data_of(tool_calls, "get_membership")
        updated_customer = self._data_of(tool_calls, "update_customer_info")

        # 依次生成业务段落，保证关键事实（单号、金额、状态、时效）完整呈现
        paragraphs: list[str] = []
        if order:
            paragraphs.append(self._order_paragraph(order))
        if cancelled:
            paragraphs.append(self._cancel_paragraph(cancelled))
        if modified:
            paragraphs.append(self._modify_paragraph(modified))
        if tracking:
            paragraphs.append(self._tracking_paragraph(tracking))
        if report:
            paragraphs.append(self._report_paragraph(report))
        if eligibility:
            paragraphs.append(self._eligibility_paragraph(eligibility))
        if created_refund:
            paragraphs.append(self._created_refund_paragraph(created_refund))
        if refund:
            paragraphs.append(self._refund_paragraph(refund))
        if customer:
            paragraphs.append(self._customer_paragraph(customer))
        if membership:
            paragraphs.append(self._membership_paragraph(membership))
        if updated_customer:
            paragraphs.append(self._updated_customer_paragraph(updated_customer))
        if analysis:
            paragraphs.append(self._analysis_paragraph(analysis))
        if solution:
            paragraphs.append(self._solution_paragraph(solution))
        if ticket:
            paragraphs.append(self._ticket_paragraph(ticket))
        if updated_ticket and not closed_ticket:
            paragraphs.append(
                f"您的工单 {updated_ticket.get('ticket_no')} 当前状态为"
                f"{self._label(updated_ticket.get('status'))}，我们会继续跟进。"
            )
        if closed_ticket:
            paragraphs.append(
                f"工单 {closed_ticket.get('ticket_no')} 已关闭，处理结果："
                f"{closed_ticket.get('resolution') or '已与客户确认解决'}。"
            )
        # 政策与 FAQ 片段：政策命中度高时只展示政策，避免无关 FAQ 干扰
        include_policy = intent in {"knowledge", "complaint_ticket", "payment_refund", "general"}
        policy_results = (policy.get("results") or []) if policy else []
        policy_strong = bool(
            policy_results and float(policy_results[0].get("score") or 0) >= 0.5
        )
        if policy and include_policy:
            snippet = self._policy_snippet(policy)
            if snippet:
                paragraphs.append(snippet)
        if faq and include_policy and not policy_strong:
            snippet = self._faq_snippet(faq)
            if snippet:
                paragraphs.append(snippet)

        if not paragraphs:
            paragraphs.append(self._generic_paragraph(tool_calls))

        issues = reflection_result.get("issues") or []
        if issues and not reflection_result.get("valid", True):
            paragraphs.append(
                "补充说明：部分信息暂未能完全确认，建议您核对上述内容；"
                "如仍有疑问，我可以为您转接人工客服进一步核实。"
            )

        # 按意图选择开场白，投诉场景先致歉安抚
        opening = "您好，"
        if intent == "complaint_ticket":
            opening = "非常抱歉给您带来不好的体验，"
        body = "\n".join(item for item in paragraphs if item)
        closing = "如需进一步操作或有其他问题，直接回复我即可。"
        return f"{opening}\n{body}\n\n{closing}"

    # -- 各业务段落 ---------------------------------------------------------
    def _order_paragraph(self, order: dict[str, Any]) -> str:
        if order.get("found") is False:
            return str(order.get("message") or "没有查询到匹配的订单。")
        parts = [
            f"已为您查询订单 {order.get('order_no')}：当前状态为"
            f"{self._label(order.get('status'))}，实付 {order.get('payable_amount', 0)} 元。"
        ]
        items = order.get("items") or []
        if items:
            names = "、".join(
                f"{item.get('name')}×{item.get('quantity', 1)}" for item in items
            )
            parts.append(f"商品：{names}。")
        receiver = order.get("receiver_name")
        address = (order.get("shipping_address") or {}).get("detail")
        if receiver or address:
            parts.append(
                "收货信息："
                + "，".join(
                    item for item in (receiver, address) if item
                )
                + "。"
            )
        return "".join(parts)

    def _cancel_paragraph(self, data: dict[str, Any]) -> str:
        if data.get("cancelled"):
            plan = data.get("refund_plan") or {}
            return (
                f"订单 {data.get('order_no')} 已成功取消，"
                f"实付 {plan.get('amount', 0)} 元将在"
                f"{plan.get('eta', '1-3 个工作日原路退回')}。"
            )
        return str(data.get("message") or "订单暂时无法取消。")

    def _modify_paragraph(self, data: dict[str, Any]) -> str:
        if data.get("modified"):
            return (
                f"订单 {data.get('order_no')} 的收货信息已修改："
                + "、".join(data.get("changed_fields") or [])
                + "，请您核对。"
            )
        return str(data.get("message") or "订单暂时无法修改。")

    def _tracking_paragraph(self, data: dict[str, Any]) -> str:
        if data.get("found") is False:
            return str(data.get("message") or "暂未查询到物流信息。")
        parts = [
            f"包裹 {data.get('tracking_no')}（{data.get('carrier')}）当前状态为"
            f"{self._label(data.get('status'))}，最新位置："
            f"{data.get('current_location') or '待更新'}。"
        ]
        events = data.get("events") or []
        if events:
            latest = events[-1]
            parts.append(
                f"最新轨迹：{latest.get('description')}（{latest.get('time')}）。"
            )
        abnormal = data.get("abnormal_analysis") or {}
        if abnormal.get("is_abnormal"):
            parts.append("该包裹存在物流异常，建议尽快联系承运商核实处理。")
        estimated = data.get("estimated_delivery_at")
        if estimated:
            parts.append(f"预计送达时间：{estimated}。")
        return "".join(parts)

    def _report_paragraph(self, data: dict[str, Any]) -> str:
        if data.get("reported"):
            return (
                f"已为您登记物流异常（异常单号 {data.get('issue_no')}，"
                f"类型：{data.get('issue_label')}），"
                "我们会联系承运商并在 4 小时内同步处理进展。"
            )
        return str(data.get("message") or "")

    def _eligibility_paragraph(self, data: dict[str, Any]) -> str:
        reasons = "；".join(str(item) for item in data.get("reasons") or [])
        if data.get("eligible"):
            return (
                f"退款资格核实：订单 {data.get('order_no')} 符合退款条件，"
                f"可退 {data.get('suggested_amount', 0)} 元（{reasons}）。"
            )
        return f"退款资格核实：订单 {data.get('order_no')} 暂不符合退款条件（{reasons}）。"

    def _created_refund_paragraph(self, data: dict[str, Any]) -> str:
        if data.get("created"):
            return (
                f"退款申请已提交，退款单号 {data.get('refund_no')}，"
                f"金额 {data.get('amount', 0)} 元，审核通过后 1-3 个工作日原路退回。"
            )
        return str(data.get("message") or "")

    def _refund_paragraph(self, data: dict[str, Any]) -> str:
        if data.get("found") is False:
            return str(data.get("message") or "暂未查询到退款记录。")
        return (
            f"退款单 {data.get('refund_no')} 当前状态为"
            f"{data.get('status_text') or self._label(data.get('status'))}，"
            f"退款金额 {data.get('amount', 0)} 元，"
            f"{data.get('eta', '审核通过后 1-3 个工作日到账')}。"
        )

    def _customer_paragraph(self, customer: dict[str, Any]) -> str:
        if customer.get("found") is False:
            return str(customer.get("message") or "未找到客户资料。")
        return (
            f"已为您查询到客户 {customer.get('name')}（{customer.get('customer_no')}），"
            f"当前会员等级 {self._label(customer.get('member_level'))}，"
            f"积分 {customer.get('points', 0)}，"
            f"累计消费 {customer.get('total_spent', 0)} 元。"
        )

    def _membership_paragraph(self, membership: dict[str, Any]) -> str:
        benefits = "、".join(membership.get("benefits") or [])
        text = f"会员权益：{membership.get('label', '')}"
        if benefits:
            text += f"，包含{benefits}"
        text += "。"
        hint = membership.get("upgrade_hint")
        if hint:
            text += f"{hint}。"
        return text

    def _updated_customer_paragraph(self, data: dict[str, Any]) -> str:
        if data.get("updated"):
            return "客户资料已更新：" + "、".join(data.get("changed_fields") or []) + "。"
        return str(data.get("message") or "")

    def _analysis_paragraph(self, analysis: dict[str, Any]) -> str:
        causes = "；".join(analysis.get("root_causes") or [])[:120]
        return (
            f"我们已记录并分析您的投诉：问题类别为{analysis.get('category_label')}，"
            f"严重程度 {analysis.get('severity')}。主要原因是{causes or '待进一步核实'}。"
        )

    def _solution_paragraph(self, solution: dict[str, Any]) -> str:
        steps = solution.get("steps") or []
        compensation = solution.get("compensation_options") or []
        text = ""
        if steps:
            text += "处理方案：" + "；".join(steps[:3]) + "。"
        if compensation:
            text += "补偿方案：" + "、".join(compensation[:2]) + "。"
        return text

    def _ticket_paragraph(self, data: dict[str, Any]) -> str:
        if data.get("created"):
            return (
                f"已为您创建工单 {data.get('ticket_no')}（优先级 {data.get('priority')}），"
                f"承诺{data.get('sla_text', '24 小时内响应')}，处理进展会及时同步给您。"
            )
        return str(data.get("message") or "")

    def _policy_snippet(self, policy: dict[str, Any]) -> str:
        results = policy.get("results") or []
        if not results:
            return ""
        top = results[0]
        content = str(top.get("content") or "")[:160]
        return f"政策依据《{top.get('title')}》：{content}"

    def _faq_snippet(self, faq: dict[str, Any]) -> str:
        results = faq.get("results") or []
        if not results:
            return ""
        top = results[0]
        return f"常见问题「{top.get('question')}」：{top.get('answer')}"

    def _generic_paragraph(self, tool_calls: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        for item in tool_calls:
            if not item.get("success"):
                continue
            data = item.get("data")
            if not isinstance(data, dict):
                continue
            message = data.get("message") or data.get("answer_hint") or data.get("summary")
            if message:
                parts.append(str(message))
        return " ".join(parts)[:400] or "已收到您的问题。"

    # ------------------------------------------------------------------ 辅助
    def _data_of(
        self, tool_calls: list[dict[str, Any]], tool: str
    ) -> dict[str, Any]:
        """取指定工具最后一个成功结果的数据。"""
        for item in reversed(tool_calls):
            if item.get("tool") == tool and item.get("success"):
                data = item.get("data")
                if isinstance(data, dict):
                    return data
        return {}

    @staticmethod
    def _label(status: str | None) -> str:
        return STATUS_LABELS.get(str(status or ""), str(status or "未知"))

    @staticmethod
    def _provider() -> str:
        try:
            return llm_manager.provider
        except Exception:  # pragma: no cover
            return "mock"

    def _remember_user(
        self, session_id: str, message: str, customer_id: int | None, task_no: str
    ) -> None:
        try:
            memory_manager.add_message(
                session_id,
                "user",
                message,
                {"customer_id": customer_id, "task_no": task_no},
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("写入用户消息失败: %s", exc)

    def _remember_assistant(
        self,
        session_id: str,
        answer: str,
        intent: str,
        task_no: str,
        customer_id: int | None,
    ) -> None:
        try:
            memory_manager.add_message(
                session_id,
                "assistant",
                answer,
                {
                    "intent": intent,
                    "task_no": task_no,
                    "customer_id": customer_id,
                    "source": "supervisor",
                },
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("写入助手消息失败: %s", exc)

    async def _retry_failed_steps(
        self,
        plan: Any,
        message: str,
        context: dict[str, Any],
        emit: Any,
    ) -> dict[str, Any] | None:
        """重试失败且不包含写工具的步骤，最多一次。"""
        from app.agents.planner.plan_schema import Plan, PlanStep
        from app.agents.subagents import BaseSubAgent

        context["retried"] = True
        retry_steps: list[PlanStep] = []
        for step in plan.steps:
            if step.status == "success":
                continue
            if set(step.tools or []) & set(BaseSubAgent.WRITE_TOOLS):
                # 写操作不自动重放，避免重复退款/建单等副作用
                continue
            retry_steps.append(
                PlanStep(
                    step=step.step,
                    title=step.title,
                    agent=step.agent,
                    action=step.action,
                    tools=list(step.tools or []),
                    depends_on=[],
                )
            )
        if not retry_steps:
            return None
        retry_plan = Plan(
            intent=plan.intent,
            summary=f"{plan.summary}（重试）",
            steps=retry_steps,
            rationale="reflection retry",
            source="retry",
        )
        return await self.executor.execute(retry_plan, message, context, emit)

    def _remember_long_term(
        self,
        session_id: str,
        message: str,
        answer: str,
        intent: str,
        task_no: str,
        customer_id: int | None,
    ) -> None:
        """写入摘要/长期/画像记忆，并刷新会话摘要（失败忽略）。"""
        try:
            owner_id = str(customer_id or session_id)
            metadata = {
                "session_id": session_id,
                "intent": intent,
                "task_no": task_no,
            }
            memory_manager.remember(
                "customer",
                owner_id,
                answer[:1000],
                scope=MemoryScope.SUMMARY,
                metadata=metadata,
            )
            if intent in {"payment_refund", "complaint_ticket", "logistics"}:
                memory_manager.remember(
                    "customer",
                    owner_id,
                    answer[:1000],
                    scope=MemoryScope.LONG_TERM,
                    metadata={**metadata, "source": "business_result"},
                    importance=0.7,
                )
            if customer_id is not None:
                memory_manager.update_profile(
                    str(customer_id),
                    {
                        "last_intent": intent,
                        "last_message": str(message or "")[:200],
                    },
                )
            memory_manager.summarize(session_id)
        except Exception as exc:  # pragma: no cover - 记忆降级
            logger.warning("写入长期记忆失败: %s", exc)

    def _update_phase_state(
        self,
        task_no: str,
        session_id: str,
        phase: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        """记录执行阶段状态并保存检查点（失败忽略）。"""
        try:
            from app.harness.state_manager.state_manager import state_manager

            if state_manager.get(task_no) is None:
                state_manager.create(
                    task_no,
                    session_id=session_id,
                    initial={"task_no": task_no, "agent": "supervisor"},
                )
            state_manager.update(task_no, phase=phase, **(data or {}))
            state_manager.save_checkpoint(task_no, label=phase)
        except Exception as exc:  # pragma: no cover - 状态管理降级
            logger.debug("写入阶段状态失败(%s): %s", phase, exc)

    def _update_state(
        self,
        task_no: str,
        session_id: str,
        status: str,
        data: dict[str, Any],
        intent: str,
    ) -> None:
        """把任务状态写入 StateManager（失败忽略）。"""
        try:
            from app.harness.state_manager.state_manager import state_manager

            agent_id = task_no
            state_manager.create(
                agent_id,
                session_id=session_id,
                initial={"task_no": task_no, "agent": "supervisor", "intent": intent},
            )
            state_manager.update(
                agent_id,
                status=status,
                task_no=task_no,
                intent=intent,
                session_id=session_id,
                result={
                    "intent": intent,
                    "tool_calls": len(data.get("tool_calls") or []),
                    "elapsed_ms": data.get("elapsed_ms"),
                },
            )
        except Exception as exc:  # pragma: no cover - 状态管理降级
            logger.debug("写入任务状态失败: %s", exc)

    @staticmethod
    def _publish(
        event_type: str,
        payload: dict[str, Any],
        *,
        task_no: str | None = None,
        session_id: str | None = None,
    ) -> None:
        """发布事件（失败仅告警，不影响主流程）。"""
        try:
            event_manager.publish(
                event_type,
                payload,
                source="supervisor_agent",
                correlation_id=task_no,
                session_id=session_id,
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("事件发布失败(%s): %s", event_type, exc)

    # 供扩展/测试使用
    def system_prompt(self, intent: str | None = None) -> str:
        """返回主控系统提示词。"""
        return build_supervisor_system_prompt(intent)


_supervisor: SupervisorAgent | None = None
_supervisor_lock = threading.Lock()


def get_supervisor_agent() -> SupervisorAgent:
    """获取主控 Agent 单例。"""
    global _supervisor
    if _supervisor is None:
        with _supervisor_lock:
            if _supervisor is None:
                _supervisor = SupervisorAgent()
    return _supervisor


__all__ = ["SupervisorAgent", "get_supervisor_agent"]
