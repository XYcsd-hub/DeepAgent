"""
ContextCompressor（上下文压缩器），主要用于 Deep Agent 的记忆管理。
它的核心作用是：控制传递给 LLM 的对话历史长度，保留最近的完整对话，将较早的对话提取成摘要，同时整合用户画像和长期记忆，减少 Token 消耗。

核心流程：
1. 初始化参数（ContextCompressor.__init__）
确定压缩窗口配置
读取 window_size（缺省取 settings.window_memory_size 或 6，最小为 2）、单条消息长度上限与摘要长度上限。

2. 压缩历史消息（compress）
拆分最近消息与早期消息
过滤非字典项，按 window_size 切分为 older 与 recent；recent 逐条清理并截断超长内容，older 交给 summarize 生成摘要。

3. 生成抽取式摘要（summarize）
折叠早期对话
按角色前缀（客户/客服）取每条消息首句前 80 字，用分号拼接并截断到 max_summary_chars，不调用 LLM。

4. 拼装记忆文本（build_memory_text）
整合长期记忆
把记忆管理器返回的会话摘要、客户画像和最多 3 条相关历史记忆转换为提示词文本。
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

class ContextCompressor:
    """对话历史压缩器。"""

    def __init__(
        self,
        window_size: int | None = None,
        max_message_chars: int | None = None,
        max_summary_chars: int = 400,
    ) -> None:
        # 第一个参数 2	最小允许值
        # 第二个参数 int(...)	实际获取到的窗口大小
        self.window_size = max(
            #优先使用 window_size，如果它没有有效值，就从 settings 配置对象中获取 window_memory_size，如果配置不存在，则使用默认值 6
            2, int(window_size or getattr(settings, "window_memory_size", 6) or 6)
        )
        self.max_message_chars = int(max_message_chars or 600)
        self.max_summary_chars = max_summary_chars

    # ------------------------------------------------------------------ 压缩
    def compress(self, history: list[dict[str, Any]] | None) -> dict[str, Any]:
        """压缩历史消息。
        返回 ``{"messages": [...], "summary": str, "dropped": int, "truncated": bool}``：
        最近 ``window_size`` 条保留原文（超长单条会截断），更早的消息折叠为摘要。
        """
        items = [item for item in (history or []) if isinstance(item, dict)]
        dropped = max(0, len(items) - self.window_size)
        older = items[:dropped]
        recent = items[dropped:]
        messages: list[dict[str, Any]] = []
        for item in recent:
            role = str(item.get("role") or "user")
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            if len(content) > self.max_message_chars:
                content = content[: self.max_message_chars] + "…（已截断）"
            messages.append({"role": role, "content": content})
        summary = self.summarize(older) if older else ""
        return {
            "messages": messages,
            "summary": summary,
            "dropped": dropped,
            "truncated": bool(dropped) or any(
                len(str(item.get("content") or "")) > self.max_message_chars for item in items
            ),
        }

    # ------------------------------------------------------------------ 摘要
    def summarize(self, messages: list[dict[str, Any]]) -> str:
        """把较早的对话压缩成要点摘要（抽取式，无需 LLM）。"""
        if not messages:
            return ""
        lines: list[str] = []
        for item in messages:
            role = "客户" if item.get("role") == "user" else "客服"
            content = str(item.get("content") or "").strip().replace("\n", " ")
            if not content:
                continue
            first_line = content.split("。")[0][:80]
            lines.append(f"{role}：{first_line}")
        summary = "；".join(lines)
        if len(summary) > self.max_summary_chars:
            summary = summary[: self.max_summary_chars] + "…"
        return summary

    def build_memory_text(self, memory_context: dict[str, Any] | None) -> str:
        """把 ``memory_manager.build_context`` 的结果转成提示词文本。"""
        if not memory_context:
            return ""
        parts: list[str] = []
        summary = str(memory_context.get("summary") or "").strip()
        if summary:
            parts.append(f"会话摘要：{summary}")
        profile = memory_context.get("profile") or {}
        if isinstance(profile, dict) and profile:
            interests = profile.get("preferences") or profile.get("tags") or profile.get("notes")
            if interests:
                parts.append(f"客户画像：{interests}")
        long_term = memory_context.get("long_term") or []
        if long_term:
            contents = [
                str(item.get("content") or "")[:120]
                for item in long_term[:3]
                if isinstance(item, dict) and item.get("content")
            ]
            if contents:
                parts.append("相关历史记忆：" + "；".join(contents))
        return "\n".join(parts)


context_compressor = ContextCompressor()

__all__ = ["ContextCompressor", "context_compressor"]
