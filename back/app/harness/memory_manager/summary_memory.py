"""
摘要记忆：把长会话压缩成摘要，优先保存到缓存（Redis），数据库不可用时仍保存在进程内。

原设计优先落 PostgreSQL（Memory 表，scope=summary），当前 24 表规范中没有 memories 表，
实际仅保存在 Redis / 进程内缓存，数据库读写方法为占位实现。

核心功能：
1. get()：读取会话摘要（Redis 缓存 -> 进程内缓存 -> 数据库占位）。
2. save()：保存摘要到进程内缓存与 Redis，返回摘要记录。
3. clear()：清空会话摘要缓存（数据库记录保留用于审计）。
4. build()：根据窗口消息生成确定性中文摘要（不依赖 LLM）。
5. stats()：统计进程内缓存摘要数量。

核心流程：
1. 摘要读取（SummaryMemory.get）
按缓存顺序获取摘要
空会话 ID 直接返回空字符串，否则依次尝试 Redis 缓存（兼容字符串与含 summary 字段的字典）、进程内 _local 缓存与数据库占位方法 _load_db。

2. 摘要保存（SummaryMemory.save）
写入本地与 Redis 缓存
构造含 session_id、summary、updated_at 的记录，会话 ID 或摘要为空时直接返回，否则写入 _local 并尝试通过 cache_repository.set_json 写入 Redis（7 天 TTL），最后调用 _save_db 占位方法补 memory_id。

3. 摘要生成（SummaryMemory.build）
确定性模板摘要
过滤字典消息后提取用户发言、客服/助手答复与去重排序的工具名，按固定模板拼接消息条数、用户关注、最近答复、涉及工具、会话 ID 与更新时间。

4. 摘要清理（SummaryMemory.clear）
移除会话摘要
从 _local 删除对应会话并调用 cache_repository.delete 删除缓存键，异常静默处理。

5. 统计与占位持久化（stats / _save_db / _load_db）
查看状态与兼容接口
stats 返回进程内摘要会话数及作用域；_save_db 与 _load_db 为无 memories 表场景下的占位实现。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.database.redis.cache_repository import cache_repository

logger = logging.getLogger(__name__)

# 摘要作用域标识
_SCOPE_SUMMARY = "summary"


# 当前 UTC ISO 时间
def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


# 截断过长文本
def _clip(text: Any, limit: int = 120) -> str:
    """截断过长文本。"""
    # 去除换行与首尾空白，超长时截断并追加省略号
    value = str(text or "").replace("\n", " ").strip()
    return value if len(value) <= limit else f"{value[:limit]}…"


# 会话摘要记忆
class SummaryMemory:
    """会话摘要记忆。"""

    # 初始化线程锁、进程内缓存、键前缀与数据库告警标记
    def __init__(self, prefix: str | None = None) -> None:
        self._lock = threading.RLock()
        self._local: dict[str, str] = {}
        self.prefix = prefix or getattr(settings, "summary_prefix", "cs:memory:summary:")
        self._db_warned = False

    # 生成摘要缓存键
    def _key(self, session_id: str) -> str:
        """缓存键。"""
        return f"{self.prefix}{session_id}"

    # ------------------------------------------------------------------ 读写
    # 获取会话摘要，未生成时返回空字符串
    def get(self, session_id: str) -> str:
        """获取会话摘要，未生成时返回空字符串。"""
        session_id = str(session_id or "")
        if not session_id:
            return ""
        # 优先读取 Redis 缓存：兼容直接存字符串或 {"summary": ...} 字典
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
        # 其次读取进程内缓存
        with self._lock:
            local = self._local.get(session_id)
        if local:
            return local
        # 最后尝试数据库（当前为占位实现，返回空字符串）
        return self._load_db(session_id)

    # 保存摘要（进程内缓存 + Redis 缓存 + 数据库占位）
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
        # 会话 ID 或摘要为空时不落库，直接返回空记录
        if not session_id or not summary:
            return record
        with self._lock:
            self._local[session_id] = summary
        # 写入 Redis 缓存（7 天过期），失败仅告警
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

    # 清空会话摘要缓存（数据库记录保留用于审计）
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
    # 根据窗口消息生成确定性中文摘要（不依赖 LLM）
    def build(
        self, messages: list[dict[str, Any]], *, session_id: str | None = None
    ) -> str:
        """根据窗口消息生成确定性中文摘要（不依赖 LLM）。"""
        messages = [item for item in messages or [] if isinstance(item, dict)]
        if not messages:
            return ""
        # 提取用户发言文本
        user_texts = [
            str(item.get("content") or "")
            for item in messages
            if item.get("role") == "user" and item.get("content")
        ]
        # 提取客服/助手发言文本
        assistant_texts = [
            str(item.get("content") or "")
            for item in messages
            if item.get("role") in {"assistant", "agent"} and item.get("content")
        ]
        # 收集涉及的工具名并去重排序
        tool_names = sorted(
            {
                str((item.get("metadata") or {}).get("tool"))
                for item in messages
                if (item.get("metadata") or {}).get("tool")
            }
        )
        # 按固定模板拼接摘要文本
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

    # 摘要记忆统计
    def stats(self) -> dict[str, Any]:
        """摘要记忆统计。"""
        with self._lock:
            return {"sessions": len(self._local), "scope": _SCOPE_SUMMARY}

    # ------------------------------------------------------------------ 持久化
    # 保存摘要到数据库（当前无 memories 表，占位实现）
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

    # 从数据库读取摘要（当前无 memories 表，占位实现）
    def _load_db(self, session_id: str) -> str:
        """24 表规范中没有 memories 表，摘要从 Redis/进程内读取。"""
        return ""


# 全局单例
summary_memory = SummaryMemory()
