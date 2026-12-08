"""上下文组装：把四类记忆整理为 Agent 可用的结构化上下文与提示文本。"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_ROLE_LABELS = {
    "user": "用户",
    "customer": "用户",
    "assistant": "客服",
    "agent": "客服",
    "system": "系统",
}


def _clip(text: Any, limit: int = 200) -> str:
    """截断文本，避免上下文过长。"""
    value = str(text or "").replace("\n", " ").strip()
    return value if len(value) <= limit else f"{value[:limit]}…"


class MemoryContextBuilder:
    """记忆上下文构建器。"""

    def build(
        self,
        short_term: list[dict[str, Any]] | None = None,
        summary: str = "",
        long_term: list[dict[str, Any]] | None = None,
        profile: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """汇总四类记忆为统一结构。

        返回：``{"short_term": [...], "summary": str, "long_term": [...], "profile": {...}}``
        """
        return {
            "short_term": self.compress(short_term or [], limit=20),
            "summary": str(summary or ""),
            "long_term": list(long_term or [])[:10],
            "profile": dict(profile or {}),
        }

    def compress(
        self,
        messages: list[dict[str, Any]],
        limit: int = 10,
        max_chars: int = 1500,
    ) -> list[dict[str, Any]]:
        """截取最近消息并裁剪单条长度。"""
        items = [item for item in messages or [] if isinstance(item, dict)]
        items = items[-max(1, int(limit or 10)) :]
        compressed: list[dict[str, Any]] = []
        for item in items:
            compressed.append(
                {
                    "role": item.get("role"),
                    "content": _clip(item.get("content"), max_chars),
                    "timestamp": item.get("timestamp"),
                    "metadata": item.get("metadata") or {},
                }
            )
        return compressed

    def to_prompt(self, context: dict[str, Any] | None = None) -> str:
        """把结构化上下文转换为中文提示文本（供 LLM 使用）。"""
        context = context or {}
        sections: list[str] = []

        short_term = context.get("short_term") or []
        if short_term:
            lines = ["【近期对话】"]
            for item in short_term[-10:]:
                role = _ROLE_LABELS.get(str(item.get("role")), "未知")
                lines.append(f"{role}：{_clip(item.get('content'), 200)}")
            sections.append("\n".join(lines))

        summary = str(context.get("summary") or "").strip()
        if summary:
            sections.append(f"【会话摘要】\n{summary}")

        long_term = context.get("long_term") or []
        if long_term:
            lines = ["【相关记忆】"]
            for item in long_term[:5]:
                content = _clip(item.get("content"), 160)
                score = item.get("score")
                suffix = f"（相关度 {float(score):.2f}）" if score is not None else ""
                lines.append(f"- {content}{suffix}")
            sections.append("\n".join(lines))

        profile = context.get("profile") or {}
        if profile:
            lines = ["【用户画像】"]
            if profile.get("name"):
                lines.append(f"- 姓名：{profile['name']}")
            if profile.get("level"):
                lines.append(f"- 会员等级：{profile['level']}")
            if profile.get("preferences"):
                lines.append("- 偏好：" + "、".join(str(item) for item in profile["preferences"]))
            if profile.get("tags"):
                lines.append("- 标签：" + "、".join(str(item) for item in profile["tags"]))
            if profile.get("notes"):
                lines.append(
                    "- 备注：" + "；".join(_clip(item, 80) for item in profile["notes"][-3:])
                )
            if len(lines) > 1:
                sections.append("\n".join(lines))

        return "\n\n".join(sections)


# 全局单例
memory_context_builder = MemoryContextBuilder()
