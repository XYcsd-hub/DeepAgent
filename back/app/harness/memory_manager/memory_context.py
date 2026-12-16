"""
记忆上下文组装：把短期、摘要、长期、画像四类记忆整理为 Agent 可用的结构化上下文与提示文本。

核心功能：
1. build()：汇总四类记忆为统一字典结构（短期记忆截取最近 20 条、长期最多 10 条）。
2. compress()：截取最近若干条消息并裁剪单条内容长度，避免上下文过长。
3. to_prompt()：把结构化上下文拼接为分段落的中文提示文本（近期对话、会话摘要、相关记忆、用户画像）。
4. _clip()：统一的文本截断工具，去除换行并追加省略号。

核心流程：
1. 上下文汇总（MemoryContextBuilder.build）
整合四类记忆
接收短期记忆、摘要文本、长期记忆与画像字典，调用 compress 压缩短期记忆为最近 20 条，长期记忆截取最多 10 条，返回统一字典结构。

2. 消息压缩（MemoryContextBuilder.compress）
裁剪消息窗口与正文
过滤非字典消息并截取最近 limit 条，对每条消息规范 role、content、timestamp、metadata 字段，并用 _clip 裁剪正文长度。

3. 文本截断（_clip）
限制单段内容长度
去除文本换行与首尾空白，超过限制长度时截断并追加省略号。

4. 提示文本生成（MemoryContextBuilder.to_prompt）
拼接中文提示段落
按近期对话（最近 10 条，角色映射中文称呼）、会话摘要、相关记忆（最多 5 条带相关度）、用户画像的顺序生成各段落，并以空行分隔返回。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# 角色英文标识到中文称呼的映射
_ROLE_LABELS = {
    "user": "用户",
    "customer": "用户",
    "assistant": "客服",
    "agent": "客服",
    "system": "系统",
}


# 截断文本，避免上下文过长
def _clip(text: Any, limit: int = 200) -> str:
    """截断文本，避免上下文过长。"""
    # 去除换行与首尾空白，超过限制时截断并追加省略号
    value = str(text or "").replace("\n", " ").strip()
    return value if len(value) <= limit else f"{value[:limit]}…"


# 记忆上下文构建器
class MemoryContextBuilder:
    """记忆上下文构建器。"""

    # 汇总四类记忆为统一结构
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
            # 短期记忆压缩后最多保留最近 20 条
            "short_term": self.compress(short_term or [], limit=20),
            "summary": str(summary or ""),
            # 长期记忆最多保留 10 条
            "long_term": list(long_term or [])[:10],
            "profile": dict(profile or {}),
        }

    # 截取最近消息并裁剪单条长度
    def compress(
        self,
        messages: list[dict[str, Any]],
        limit: int = 10,
        max_chars: int = 1500,
    ) -> list[dict[str, Any]]:
        """截取最近消息并裁剪单条长度。"""
        # 只保留字典类型的消息，并截取最后 limit 条
        items = [item for item in messages or [] if isinstance(item, dict)]
        items = items[-max(1, int(limit or 10)) :]
        compressed: list[dict[str, Any]] = []
        # 规范化每条消息的字段并裁剪正文长度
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

    # 把结构化上下文转换为中文提示文本（供 LLM 使用）
    def to_prompt(self, context: dict[str, Any] | None = None) -> str:
        """把结构化上下文转换为中文提示文本（供 LLM 使用）。"""
        context = context or {}
        sections: list[str] = []

        # 近期对话：只取最近 10 条，角色转中文称呼
        short_term = context.get("short_term") or []
        if short_term:
            lines = ["【近期对话】"]
            for item in short_term[-10:]:
                role = _ROLE_LABELS.get(str(item.get("role")), "未知")
                lines.append(f"{role}：{_clip(item.get('content'), 200)}")
            sections.append("\n".join(lines))

        # 会话摘要：有内容时单独成段
        summary = str(context.get("summary") or "").strip()
        if summary:
            sections.append(f"【会话摘要】\n{summary}")

        # 相关记忆：最多展示 5 条，带相关度分数
        long_term = context.get("long_term") or []
        if long_term:
            lines = ["【相关记忆】"]
            for item in long_term[:5]:
                content = _clip(item.get("content"), 160)
                score = item.get("score")
                suffix = f"（相关度 {float(score):.2f}）" if score is not None else ""
                lines.append(f"- {content}{suffix}")
            sections.append("\n".join(lines))

        # 用户画像：按字段逐行拼接，全部为空时跳过该段落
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
                    # 备注只显示最近 3 条并截断长度
                    "- 备注：" + "；".join(_clip(item, 80) for item in profile["notes"][-3:])
                )
            if len(lines) > 1:
                sections.append("\n".join(lines))

        # 各段落之间用空行分隔
        return "\n\n".join(sections)


# 全局单例
memory_context_builder = MemoryContextBuilder()
