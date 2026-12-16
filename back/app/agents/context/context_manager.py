"""
ContextManager（上下文管理器），它是 Deep Agent 中负责组装 LLM 输入上下文的核心模块。

它的核心作用是：从记忆管理器获取历史对话和长期记忆，调用上下文压缩器整理历史消息，再结合系统提示词、技能指令、工具执行结果和用户当前问题，

最终组装成 LLM 所需的 messages 列表。你可以把它理解为 Agent 的一个上下文组装中心。

核心流程：
1. 收集共享上下文（build_context）
汇总历史与记忆
调用 get_history 获取会话历史（或使用传入 history），从 memory_manager.build_context 读取记忆，经 compressor 压缩与拼装后返回 recent_messages、history_summary、memory_text、profile 等字段。

2. 读取会话历史（get_history）
加载短期记忆
调用 memory_manager.get_short_term(session_id)，异常时记录告警并返回空列表。

3. 组装 LLM 消息（build_messages）
构建 messages 列表
按序拼接系统提示词、自定义指令、客服提示词、匹配技能、会话记忆与早期摘要作为 system 消息，再追加最近历史消息、格式化的工具结果和当前用户问题。

4. 构造回答消息（build_answer_messages）
带校验提示的最终回答
当 reflection.valid 为 False 时将 issues 拼成额外系统约束，交给 build_messages 提醒模型说明信息缺口。

5. 格式化工具结果（format_tool_results / summarize_tool_results）
压缩工具输出
把 tool_calls 精简为 tool/success/data/error 后序列化为 JSON 并按 limit 截断，或生成中文要点摘要供兜底回答使用。
"""

from __future__ import annotations

import json
import logging
from typing import Any

from app.agents.context.context_compressor import ContextCompressor, context_compressor
from app.agents.prompts.customer_service_prompt import build_customer_service_prompt
from app.agents.prompts.system_prompt import build_system_prompt
from app.harness.memory_manager.memory_manager import memory_manager

logger = logging.getLogger(__name__)

class ContextManager:
    """Agent 上下文组装器。"""

    def __init__(self, compressor: ContextCompressor | None = None) -> None:
        self.compressor = compressor or context_compressor

    # ------------------------------------------------------------------ 上下文
    def build_context(
        self,
        *,
        session_id: str,
        customer_id: int | None = None,
        query: str = "",
        history: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """收集对话历史与记忆，返回共享上下文（供 Planner/Executor/工具使用）。"""
        history = history if history is not None else self.get_history(session_id)
        memory_context: dict[str, Any] = {}
        try:
            memory_context = memory_manager.build_context(session_id, query=query or "")
        except Exception as exc:  # pragma: no cover - 记忆降级
            logger.warning("读取记忆上下文失败: %s", exc)
        compressed = self.compressor.compress(history)
        memory_text = self.compressor.build_memory_text(memory_context)
        return {
            "session_id": session_id,
            "customer_id": customer_id,
            "query": query,
            "history": history,
            "recent_messages": compressed["messages"],
            "history_summary": compressed["summary"],
            "memory_context": memory_context,
            "memory_text": memory_text,
            "profile": memory_context.get("profile") or {},
            "role": "admin",
            "emit": None,
        }

    # ------------------------------------------------------------------ 获取历史
    def get_history(self, session_id: str) -> list[dict[str, Any]]:
        """从短期记忆读取会话历史。"""
        try:
            return memory_manager.get_short_term(session_id)
        except Exception as exc:  # pragma: no cover
            logger.warning("读取会话历史失败: %s", exc)
            return []

    # ------------------------------------------------------------------ messages
    def build_messages(
        self,
        query: str,
        context: dict[str, Any] | None = None,
        *,
        intent: str | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        extra_system: str | None = None,
    ) -> list[dict[str, Any]]:
        """组装发送给 LLM 的 messages 列表。"""
        context = context or {}
        system_parts = [build_system_prompt(extra=extra_system)]
        custom_prompt = str(
            (context.get("agent_config") or {}).get("system_prompt") or ""
        ).strip()
        if custom_prompt:
            system_parts.insert(
                0, f"## Agent 自定义指令\n{custom_prompt[:2000]}"
            )
        service_prompt = build_customer_service_prompt(intent=intent)
        if service_prompt:
            system_parts.append(service_prompt)
        skill = context.get("skill") or {}
        if isinstance(skill, dict) and skill.get("content"):
            system_parts.append(
                f"## 本次匹配技能：{skill.get('name') or 'skill'}\n"
                f"{str(skill.get('content'))[:4000]}"
            )
        memory_text = str(context.get("memory_text") or "").strip()
        if memory_text:
            system_parts.append(f"## 会话记忆\n{memory_text}")
        summary = str(context.get("history_summary") or "").strip()
        if summary:
            system_parts.append(f"## 早期对话摘要\n{summary}")

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": "\n\n".join(system_parts)}
        ]
        for item in context.get("recent_messages") or []:
            role = str(item.get("role") or "user")
            if role not in {"user", "assistant", "system"}:
                role = "user"
            messages.append({"role": role, "content": str(item.get("content") or "")})
        if tool_calls:
            messages.append(
                {
                    "role": "system",
                    "content": "## 工具执行结果（JSON）\n" + self.format_tool_results(tool_calls),
                }
            )
        messages.append({"role": "user", "content": query})
        return messages

    # ------------------------------------------------------------------ 回答消息
    def build_answer_messages(
        self,
        query: str,
        context: dict[str, Any],
        *,
        intent: str,
        tool_calls: list[dict[str, Any]],
        reflection: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """构造最终回答所需的 messages（带结果校验提示）。"""
        extra = ""
        if reflection and not reflection.get("valid", True):
            issues = "；".join(str(item) for item in reflection.get("issues") or [])
            extra = f"注意：本次执行存在信息缺口（{issues}），回答中请说明并建议转人工核实。"
        return self.build_messages(
            query,
            context,
            intent=intent,
            tool_calls=tool_calls,
            extra_system=extra or None,
        )

    # ------------------------------------------------------------------ 工具结果
    @staticmethod
    def format_tool_results(tool_calls: list[dict[str, Any]], limit: int = 6000) -> str:
        """把工具结果格式化为 JSON 文本（截断超长内容）。"""
        simplified: list[dict[str, Any]] = []
        for item in tool_calls or []:
            if not isinstance(item, dict):
                continue
            simplified.append(
                {
                    "tool": item.get("tool"),
                    "success": item.get("success"),
                    "data": item.get("data"),
                    "error": item.get("error"),
                }
            )
        text = json.dumps(simplified, ensure_ascii=False, default=str)
        if len(text) > limit:
            text = text[:limit] + "…（结果已截断）"
        return text

    # ------------------------------------------------------------------ 工具结果摘要
    @staticmethod
    def summarize_tool_results(tool_calls: list[dict[str, Any]], limit: int = 1200) -> str:
        """生成工具结果的中文要点（供兜底回答使用）。"""
        parts: list[str] = []
        for item in tool_calls or []:
            if not isinstance(item, dict):
                continue
            tool = item.get("tool")
            data = item.get("data")
            if item.get("success") and isinstance(data, dict):
                summary = data.get("summary") or data.get("message") or data.get("status_text")
                if summary:
                    parts.append(f"{tool}：{summary}")
                    continue
            if not item.get("success"):
                parts.append(f"{tool}：执行失败（{item.get('error')}）")
        text = "；".join(parts)
        return text[:limit]


context_manager = ContextManager()

__all__ = ["ContextManager", "context_manager"]
