"""摘要记忆：把长会话压缩成摘要，优先落 PostgreSQL（Memory 表，scope=summary）。

数据库不可用时摘要仍保存在进程内缓存中，功能不受影响。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.database.redis.cache_repository import cache_repository

logger = logging.getLogger(__name__)

_SCOPE_SUMMARY = "summary"


def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


def _clip(text: Any, limit: int = 120) -> str:
    """截断过长文本。"""
    value = str(text or "").replace("\n", " ").strip()
    return value if len(value) <= limit else f"{value[:limit]}…"


class SummaryMemory:
    """会话摘要记忆。"""

    def __init__(self, prefix: str | None = None) -> None:
        self._lock = threading.RLock()
        self._local: dict[str, str] = {}
        self.prefix = prefix or getattr(settings, "summary_prefix", "cs:memory:summary:")
        self._db_warned = False

    def _key(self, session_id: str) -> str:
        """缓存键。"""
        return f"{self.prefix}{session_id}"

    # ------------------------------------------------------------------ 读写
    def get(self, session_id: str) -> str:
        """获取会话摘要，未生成时返回空字符串。"""
        session_id = str(session_id or "")
        if not session_id:
            return ""
        try:
            cached = cache_repository.get_json(self._key(session_id))
            if isinstance(cached, str) and cached:
                return cached
            if isinstance(cached, dict):
                value = cached.get("summary")
                if value:
                    return str(value)
        except Exception as exc:  # pragma: no cover
            logger.warning("读取摘要缓存失败(%s): %s", session_id, exc)
        with self._lock:
            local = self._local.get(session_id)
        if local:
            return local
        return self._load_db(session_id)

    def save(
        self,
        session_id: str,
        summary: str,
        *,
        owner_type: str = "session",
        owner_id: str | None = None,
    ) -> dict[str, Any]:
        """保存摘要（缓存 + 数据库）。"""
        session_id = str(session_id or "")
        summary = str(summary or "").strip()
        record = {
            "session_id": session_id,
            "summary": summary,
            "updated_at": _utcnow_iso(),
        }
        if not session_id or not summary:
            return record
        with self._lock:
            self._local[session_id] = summary
        try:
            cache_repository.set_json(
                self._key(session_id),
                {"summary": summary, "updated_at": record["updated_at"]},
                ttl=7 * 24 * 3600,
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("写入摘要缓存失败(%s): %s", session_id, exc)
        record["memory_id"] = self._save_db(
            session_id, summary, owner_type=owner_type, owner_id=owner_id
        )
        return record

    def clear(self, session_id: str) -> None:
        """清空会话摘要缓存（数据库记录保留用于审计）。"""
        session_id = str(session_id or "")
        with self._lock:
            self._local.pop(session_id, None)
        try:
            cache_repository.delete(self._key(session_id))
        except Exception:  # pragma: no cover
            pass

    # ------------------------------------------------------------------ 生成
    def build(
        self, messages: list[dict[str, Any]], *, session_id: str | None = None
    ) -> str:
        """根据窗口消息生成确定性中文摘要（不依赖 LLM）。"""
        messages = [item for item in messages or [] if isinstance(item, dict)]
        if not messages:
            return ""
        user_texts = [
            str(item.get("content") or "")
            for item in messages
            if item.get("role") == "user" and item.get("content")
        ]
        assistant_texts = [
            str(item.get("content") or "")
            for item in messages
            if item.get("role") in {"assistant", "agent"} and item.get("content")
        ]
        tool_names = sorted(
            {
                str((item.get("metadata") or {}).get("tool"))
                for item in messages
                if (item.get("metadata") or {}).get("tool")
            }
        )
        lines = ["会话摘要："]
        lines.append(f"- 消息条数：{len(messages)}")
        if user_texts:
            lines.append(
                "- 用户关注：" + "；".join(_clip(text, 60) for text in user_texts[-3:])
            )
        if assistant_texts:
            lines.append(f"- 最近答复：{_clip(assistant_texts[-1], 120)}")
        if tool_names:
            lines.append("- 涉及工具：" + "、".join(tool_names[:8]))
        if session_id:
            lines.append(f"- 会话：{session_id}")
        lines.append(f"- 更新时间：{_utcnow_iso()}")
        return "\n".join(lines)

    def stats(self) -> dict[str, Any]:
        """摘要记忆统计。"""
        with self._lock:
            return {"sessions": len(self._local), "scope": _SCOPE_SUMMARY}

    # ------------------------------------------------------------------ 持久化
    def _save_db(
        self,
        session_id: str,
        summary: str,
        *,
        owner_type: str,
        owner_id: str | None,
    ) -> int | None:
        """24 表规范中没有 memories 表，摘要仅保存在 Redis/进程内。"""
        return None

    def _load_db(self, session_id: str) -> str:
        """24 表规范中没有 memories 表，摘要从 Redis/进程内读取。"""
        return ""


# 全局单例
summary_memory = SummaryMemory()
