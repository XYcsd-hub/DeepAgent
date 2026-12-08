"""上下文压缩：按 ``settings.window_memory_size`` 截断历史并生成摘要。"""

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
        self.window_size = max(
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
