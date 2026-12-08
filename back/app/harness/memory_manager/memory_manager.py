"""记忆统一管理：短期 / 摘要 / 长期 / 画像四类记忆的读写与上下文汇总。

依赖降级策略：

* 短期/摘要/画像记忆使用 Redis，Redis 不可用时退化为进程内存储；
* 长期记忆使用 Milvus，Milvus 不可用时退化为内存向量检索；
* 24 表规范中没有 memories 表，记忆不写入 PostgreSQL。

任何依赖异常都只记录 warning，不阻断对话主流程。
"""

from __future__ import annotations

import contextlib
import json
import logging
from datetime import datetime, timezone
from typing import Any

from app.core.constants import EventType, MemoryScope
from app.harness.memory_manager.long_term_memory import LongTermMemory, long_term_memory
from app.harness.memory_manager.memory_context import (
    MemoryContextBuilder,
    memory_context_builder,
)
from app.harness.memory_manager.memory_retriever import (
    MemoryRetriever,
    memory_retriever,
)
from app.harness.memory_manager.profile_memory import ProfileMemory, profile_memory
from app.harness.memory_manager.short_term_memory import (
    ShortTermMemory,
    short_term_memory,
)
from app.harness.memory_manager.summary_memory import SummaryMemory, summary_memory

logger = logging.getLogger(__name__)


def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


class MemoryManager:
    """记忆管理器（进程内单例，供 Agent / API 共同使用）。"""

    def __init__(
        self,
        short_term: ShortTermMemory | None = None,
        summary: SummaryMemory | None = None,
        long_term: LongTermMemory | None = None,
        profile: ProfileMemory | None = None,
        retriever: MemoryRetriever | None = None,
        context: MemoryContextBuilder | None = None,
    ) -> None:
        self.short_term = short_term or short_term_memory
        self.summary = summary or summary_memory
        self.long_term = long_term or long_term_memory
        self.profile = profile or profile_memory
        self.retriever = retriever or memory_retriever
        self.context = context or memory_context_builder
        try:
            self.retriever.bind(self)
        except Exception:  # pragma: no cover - 自定义检索器可能不支持
            pass

    # ------------------------------------------------------------------ 短期
    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """追加一条会话消息到短期记忆。"""
        item = self.short_term.add(session_id, role, content, metadata)
        return item

    def get_short_term(self, session_id: str) -> list[dict[str, Any]]:
        """读取会话短期记忆。"""
        return self.short_term.get(session_id)

    def clear_short_term(self, session_id: str) -> None:
        """清空会话短期记忆。"""
        self.short_term.clear(session_id)

    # ------------------------------------------------------------------ 摘要
    def summarize(self, session_id: str, force: bool = False) -> str:
        """生成（或复用）会话摘要。

        未达窗口阈值且已有摘要时直接复用；``force=True`` 强制重新生成。
        """
        session_id = str(session_id or "")
        messages = self.get_short_term(session_id)
        cached = self.summary.get(session_id)
        threshold = max(2, int(self.short_term.window_size) // 2)
        if not force and cached and len(messages) < threshold:
            return cached
        text = self.summary.build(messages, session_id=session_id)
        if not text:
            return cached
        self.summary.save(session_id, text)
        return text

    # ------------------------------------------------------------------ 长期
    def remember(
        self,
        owner_type: str,
        owner_id: str,
        content: str,
        *,
        scope: str = MemoryScope.LONG_TERM,
        metadata: dict[str, Any] | None = None,
        importance: float = 0.5,
    ) -> dict[str, Any]:
        """写入一条记忆（长期 / 摘要 / 画像）。"""
        owner_type = str(owner_type or "customer")
        owner_id = str(owner_id or "")
        scope = str(scope or MemoryScope.LONG_TERM)
        metadata = dict(metadata or {})
        importance = max(0.0, min(1.0, float(importance or 0.5)))

        if scope == MemoryScope.PROFILE:
            payload = self._profile_payload(content)
            profile = self.profile.update(owner_id, payload)
            record = {
                "id": None,
                "scope": MemoryScope.PROFILE,
                "owner_type": owner_type,
                "owner_id": owner_id,
                "content": content,
                "importance": importance,
                "metadata": metadata,
                "profile": profile,
                "created_at": _utcnow_iso(),
            }
            self._publish(record)
            return record

        if scope == MemoryScope.SUMMARY:
            session_id = str(metadata.get("session_id") or owner_id)
            saved = self.summary.save(
                session_id, str(content), owner_type=owner_type, owner_id=owner_id
            )
            record = {
                "id": saved.get("memory_id"),
                "scope": MemoryScope.SUMMARY,
                "owner_type": owner_type,
                "owner_id": owner_id,
                "content": str(content),
                "importance": importance,
                "metadata": metadata,
                "created_at": _utcnow_iso(),
            }
            self._publish(record)
            return record

        # 长期记忆：先写向量库，再补数据库元数据
        memory_id = self._save_db_memory(
            scope=MemoryScope.LONG_TERM,
            owner_type=owner_type,
            owner_id=owner_id,
            content=str(content),
            importance=importance,
        )
        stored = self.long_term.add(
            owner_type,
            owner_id,
            str(content),
            metadata=metadata,
            importance=importance,
            memory_id=memory_id,
        )
        record = {
            "id": memory_id,
            "memory_id": memory_id,
            "embedding_id": stored.get("embedding_id"),
            "scope": MemoryScope.LONG_TERM,
            "owner_type": owner_type,
            "owner_id": owner_id,
            "content": str(content),
            "importance": importance,
            "metadata": {**metadata, "embedding_id": stored.get("embedding_id")},
            "created_at": _utcnow_iso(),
        }
        self._publish(record)
        return record

    def recall(
        self, query: str, owner_id: str | None = None, top_k: int = 3
    ) -> list[dict[str, Any]]:
        """检索与查询相关的长期记忆。"""
        return self.retriever.retrieve(query, owner_id=owner_id, top_k=top_k)

    def delete(self, memory_id: Any) -> bool:
        """删除一条长期记忆（Milvus/本地向量）。"""
        try:
            return self.long_term.delete(str(memory_id))
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("删除记忆失败(%s): %s", memory_id, exc)
            return False

    # ------------------------------------------------------------------ 画像
    def get_profile(self, owner_id: str) -> dict[str, Any]:
        """获取用户画像。"""
        return self.profile.get(owner_id)

    def update_profile(self, owner_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        """更新用户画像。"""
        return self.profile.update(owner_id, fields)

    # ------------------------------------------------------------------ 上下文
    def build_context(self, session_id: str, query: str = "") -> dict[str, Any]:
        """汇总四类记忆，返回上下文结构。"""
        session_id = str(session_id or "")
        short_term = self.get_short_term(session_id)
        summary = self.summary.get(session_id)
        owner_id = self._infer_owner_id(short_term)
        long_term = self.recall(query, owner_id=owner_id, top_k=3) if query else []
        profile = self.get_profile(owner_id) if owner_id else {}
        return self.context.build(
            short_term=short_term,
            summary=summary,
            long_term=long_term,
            profile=profile,
        )

    def build_prompt(self, session_id: str, query: str = "") -> str:
        """把上下文转换为中文提示文本。"""
        return self.context.to_prompt(self.build_context(session_id, query))

    # ------------------------------------------------------------------ 快照
    def snapshot(self) -> dict[str, Any]:
        """返回记忆体系完整快照（供 /harness/memory 与前端面板）。"""
        stats = self.stats()
        try:
            sessions = self.short_term.sessions()
        except Exception:  # pragma: no cover
            sessions = sorted(getattr(self.short_term, "_local", {}))
        with getattr(self.summary, "_lock", contextlib.nullcontext()):
            summary = dict(getattr(self.summary, "_local", {}))
        with getattr(self.profile, "_lock", contextlib.nullcontext()):
            profile = {
                key: dict(value)
                for key, value in getattr(self.profile, "_local", {}).items()
            }
        long_term: list[dict[str, Any]] = []
        for item in list(getattr(self.long_term, "_local", {}).values()):
            long_term.append(
                {
                    "id": item.get("id"),
                    "content": item.get("content"),
                    "importance": (item.get("metadata") or {}).get("importance"),
                    "metadata": item.get("metadata") or {},
                }
            )
        return {
            "stats": stats,
            "short_term": sessions,
            "summary": summary,
            "profile": profile,
            "long_term": long_term,
        }

    # ------------------------------------------------------------------ 统计
    def stats(self) -> dict[str, Any]:
        """记忆体系统计（供 /harness/memory 使用）。"""
        try:
            short_stats = self.short_term.stats()
        except Exception:  # pragma: no cover
            short_stats = {}
        try:
            long_stats = self.long_term.stats()
        except Exception:  # pragma: no cover
            long_stats = {}
        return {
            "short_term": short_stats,
            "summary": {"sessions": len(getattr(self.summary, "_local", {})), "scope": MemoryScope.SUMMARY},
            "long_term": long_stats,
            "profile": {"profiles": getattr(self.profile, "count", lambda: 0)()},
            "scope": list(MemoryScope.ALL),
        }

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _infer_owner_id(short_term: list[dict[str, Any]]) -> str | None:
        """从最近消息元数据推断客户 ID。"""
        for item in reversed(short_term or []):
            metadata = item.get("metadata") or {}
            for key in ("customer_id", "owner_id", "user_id"):
                value = metadata.get(key)
                if value is not None and str(value):
                    return str(value)
        return None

    @staticmethod
    def _profile_payload(content: Any) -> dict[str, Any]:
        """把画像记忆内容解析成字典。"""
        if isinstance(content, dict):
            return dict(content)
        text = str(content or "").strip()
        if not text:
            return {}
        try:
            value = json.loads(text)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass
        return {"notes": [text]}

    def _save_db_memory(
        self,
        *,
        scope: str,
        owner_type: str,
        owner_id: str,
        content: str,
        importance: float,
        summary: str | None = None,
    ) -> int | None:
        """24 表规范中没有 memories 表；长期记忆元数据由 Milvus/Redis 保存。"""
        return None

    # ------------------------------------------------------------------ 管理
    def list_memories(
        self, owner_id: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """列出长期记忆（Milvus 不可用时读取本地向量兜底）。"""
        items: list[dict[str, Any]] = []
        local = getattr(self.long_term, "_local", {}) or {}
        for doc_id, item in local.items():
            metadata = dict(item.get("metadata") or {})
            if owner_id is not None and str(metadata.get("owner_id")) != str(owner_id):
                continue
            items.append(
                {
                    "id": str(doc_id),
                    "scope": MemoryScope.LONG_TERM,
                    "owner_type": metadata.get("owner_type", "customer"),
                    "owner_id": metadata.get("owner_id", ""),
                    "content": item.get("content", ""),
                    "importance": float(metadata.get("importance", 0.5) or 0.5),
                    "metadata": metadata,
                    "created_at": None,
                }
            )
        return items[: max(1, int(limit or 50))]

    def _publish(self, record: dict[str, Any]) -> None:
        """发布记忆更新事件（失败仅告警）。"""
        try:
            from app.harness.event_manager.event_manager import event_manager

            event_manager.publish(
                EventType.SYSTEM,
                {
                    "action": "memory.updated",
                    "scope": record.get("scope"),
                    "owner_type": record.get("owner_type"),
                    "owner_id": record.get("owner_id"),
                    "importance": record.get("importance"),
                },
                source="memory_manager",
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("记忆事件发布失败: %s", exc)


# 全局单例：其它模块直接 ``from app.harness.memory_manager.memory_manager import memory_manager``
memory_manager = MemoryManager()
