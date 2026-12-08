"""任务提示词：计划生成、子 Agent 任务、最终回答与反思提示词构造。"""

from __future__ import annotations

import json
from typing import Any


def _format_context(context: dict[str, Any] | None, limit: int = 800) -> str:
    """把上下文字典压缩成提示词片段。"""
    if not context:
        return "（无）"
    keys = ("intent", "customer_id", "session_id", "order_no", "ticket_no", "history_summary", "memory_summary")
    picked = {key: context[key] for key in keys if context.get(key) not in (None, "", [], {})}
    if not picked:
        picked = {"session_id": context.get("session_id")}
    text = json.dumps(picked, ensure_ascii=False, default=str)
    return text[:limit]


def build_task_prompt(task: str | dict[str, Any], context: dict[str, Any] | None = None) -> str:
    """构造单个任务的执行提示词。"""
    if isinstance(task, dict):
        title = task.get("title") or task.get("step") or "处理客户问题"
        agent = task.get("agent") or "supervisor"
        tools = task.get("tools") or []
        lines = [
            f"任务：{title}",
            f"负责子 Agent：{agent}",
            f"可用工具：{', '.join(tools) if tools else '按需选择'}",
            f"会话上下文：{_format_context(context)}",
            "要求：只调用必要的工具，基于工具结果给出中文结论，不得编造数据。",
        ]
        return "\n".join(lines)
    return (
        f"任务：{task}\n"
        f"会话上下文：{_format_context(context)}\n"
        "要求：先明确客户诉求，再选择工具获取事实，最后用中文给出可执行结论。"
    )


def build_plan_prompt(
    query: str,
    context: dict[str, Any] | None = None,
    agents: list[dict[str, Any]] | None = None,
) -> str:
    """构造计划生成提示词（要求 LLM 返回 JSON）。"""
    agent_lines = []
    for agent in agents or []:
        agent_lines.append(
            f"- {agent.get('name')}：{agent.get('description')}；工具：{', '.join(agent.get('tools') or [])}"
        )
    return (
        "你是客服任务规划器。请把客户诉求拆解为 2~4 个可执行步骤，并只输出 JSON。\n\n"
        f"客户诉求：{query}\n"
        f"会话上下文：{_format_context(context)}\n\n"
        "可用子 Agent：\n" + "\n".join(agent_lines) + "\n\n"
        "输出 JSON 结构：\n"
        '{"intent": "order_inquiry|payment_refund|logistics|complaint_ticket|knowledge|account|general", '
        '"summary": "一句话计划说明", '
        '"steps": [{"title": "步骤标题", "agent": "子Agent名称", "action": "read|write|analyze", '
        '"tools": ["工具名"], "depends_on": [前置步骤序号]}]}\n'
        "约束：步骤 2~4 个；agent 必须是上面列出的名称；工具名必须属于该 Agent；"
        "写操作只在客户明确要求时安排；只输出 JSON，不要解释。"
    )


def build_subagent_prompt(
    agent_name: str,
    description: str,
    tools: list[str],
    query: str,
    context: dict[str, Any] | None = None,
) -> str:
    """构造子 Agent 的推理提示词。"""
    return (
        f"你是客服系统的「{agent_name}」子 Agent，职责：{description}。\n"
        f"可用工具：{', '.join(tools) or '无'}。\n"
        f"客户原话：{query}\n"
        f"会话上下文：{_format_context(context)}\n"
        "请选择 1~3 个工具获取事实，基于结果用中文总结；没有把握时说明缺少哪些信息。"
    )


def build_answer_prompt(
    query: str,
    tool_calls: list[dict[str, Any]] | None = None,
    *,
    intent: str | None = None,
    reflection: dict[str, Any] | None = None,
) -> str:
    """构造最终回答提示词（把工具结果交给 LLM）。"""
    results_text = json.dumps(tool_calls or [], ensure_ascii=False, default=str)[:6000]
    reflection_text = ""
    if reflection:
        reflection_text = (
            f"\n结果校验：valid={reflection.get('valid')}，问题={reflection.get('issues')}，"
            f"置信度={reflection.get('confidence')}。如存在问题请谨慎措辞或补充说明。"
        )
    return (
        "请基于以下工具执行结果，用中文回答客户，不要编造工具结果中不存在的信息。\n\n"
        f"客户原话：{query}\n"
        f"识别意图：{intent or 'general'}\n"
        f"工具结果（JSON）：{results_text}"
        f"{reflection_text}\n\n"
        "回答要求：先直接回应客户，再分点说明关键事实（单号/金额/时效/状态），"
        "最后给出下一步动作；300 字以内，不要暴露工具名和内部字段名。"
    )


def build_reflection_prompt(
    query: str,
    plan: dict[str, Any] | list[dict[str, Any]],
    results: list[dict[str, Any]],
) -> str:
    """构造反思提示词。"""
    return (
        "请检查客服任务执行结果是否完整、是否回答了客户问题，并输出 JSON：\n"
        '{"valid": true/false, "issues": ["..."], "confidence": 0.0-1.0}\n\n'
        f"客户问题：{query}\n"
        f"执行计划：{json.dumps(plan, ensure_ascii=False, default=str)[:2000]}\n"
        f"执行结果：{json.dumps(results, ensure_ascii=False, default=str)[:4000]}"
    )


__all__ = [
    "build_task_prompt",
    "build_plan_prompt",
    "build_subagent_prompt",
    "build_answer_prompt",
    "build_reflection_prompt",
]
