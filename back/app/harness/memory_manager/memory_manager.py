"""
记忆统一管理：短期 / 摘要 / 长期 / 画像四类记忆的读写与上下文汇总。

依赖降级策略：

* 短期/摘要/画像记忆使用 Redis，Redis 不可用时退化为进程内存储；
* 长期记忆使用 Milvus，Milvus 不可用时退化为内存向量检索；
* 24 表规范中没有 memories 表，记忆不写入 PostgreSQL。

任何依赖异常都只记录 warning，不阻断对话主流程。

核心功能：
1. 短期记忆：add_message / get_short_term / clear_short_term 读写会话消息窗口。
2. 摘要记忆：summarize() 按阈值复用或重新生成会话摘要。
3. 记忆写入：remember() 按 scope 写入长期 / 摘要 / 画像记忆并发布记忆更新事件。
4. 记忆检索：recall() / delete() 检索或删除长期记忆。
5. 画像读写：get_profile / update_profile。
6. 上下文汇总：build_context() / build_prompt() 组装四类记忆及中文提示文本。
7. 观测接口：snapshot() / stats() / list_memories() 提供记忆体系快照、统计与列表。

核心流程：
1. 组件初始化与绑定（MemoryManager.__init__）
装配记忆组件
默认注入短期、摘要、长期、画像记忆单例与检索器、上下文构建器，并调用 retriever.bind 把自身绑定给检索器以访问本地记忆。

2. 短期记忆读写（add_message / get_short_term / clear_short_term）
维护会话消息窗口
分别转发给 ShortTermMemory 的 add、get 与 clear 方法，读写或清空指定会话的窗口消息。

3. 会话摘要生成（MemoryManager.summarize）
按阈值复用或重建摘要
读取短期消息与缓存摘要，未强制刷新且消息数未达窗口一半阈值时直接返回缓存，否则调用 summary.build 重新生成并保存。

4. 记忆写入（MemoryManager.remember）
按作用域写入记忆
按 scope 分流：画像作用域解析内容后调用 profile.update 合并，摘要作用域调用 summary.save 保存，长期记忆则调用 long_term.add 写入向量库，随后统一通过 _publish 发布记忆更新事件。

5. 记忆检索与删除（recall / delete）
查询与移除长期记忆
recall 转发给 MemoryRetriever.retrieve 检索相关记忆，delete 调用 long_term.delete 删除指定记忆并捕获异常返回 False。

6. 上下文与观测（build_context / build_prompt / snapshot / stats / list_memories）
组装上下文与输出快照
build_context 从短期消息推断 owner_id 并汇总四类记忆，build_prompt 转为中文提示文本；snapshot 汇总统计与各组件本地缓存视图，stats 返回各组件的统计信息，list_memories 列出本地兜底长期记忆。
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


# 当前 UTC ISO 时间
def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


# 记忆管理器（进程内单例，供 Agent / API 共同使用）
class MemoryManager:
    """记忆管理器（进程内单例，供 Agent / API 共同使用）。"""

    # 初始化四类记忆组件与上下文构建器，并把管理器绑定到检索器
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
        # 让检索器可以访问画像/摘要等本地记忆
        try:
            self.retriever.bind(self)
        except Exception:  # pragma: no cover - 自定义检索器可能不支持
            pass

    # ------------------------------------------------------------------ 短期
    # 追加一条会话消息到短期记忆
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

    # 读取会话短期记忆
    def get_short_term(self, session_id: str) -> list[dict[str, Any]]:
        """读取会话短期记忆。"""
        return self.short_term.get(session_id)

    # 清空会话短期记忆
    def clear_short_term(self, session_id: str) -> None:
        """清空会话短期记忆。"""
        self.short_term.clear(session_id)

    # ------------------------------------------------------------------ 摘要
    # 生成（或复用）会话摘要
    def summarize(self, session_id: str, force: bool = False) -> str:
        """生成（或复用）会话摘要。

        未达窗口阈值且已有摘要时直接复用；``force=True`` 强制重新生成。
        """
        session_id = str(session_id or "")
        messages = self.get_short_term(session_id)
        cached = self.summary.get(session_id)
        # 阈值取短期记忆窗口大小的一半，至少为 2 条
        threshold = max(2, int(self.short_term.window_size) // 2)
        # 未强制刷新且已有缓存、消息数未达阈值时复用旧摘要
        if not force and cached and len(messages) < threshold:
            return cached
        text = self.summary.build(messages, session_id=session_id)
        # 生成结果为空时保留原有摘要
        if not text:
            return cached
        self.summary.save(session_id, text)
        return text

    # ------------------------------------------------------------------ 长期
    # 写入一条记忆（按 scope 区分长期 / 摘要 / 画像）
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
        # 规范化入参，重要度限制在 0~1 之间
        owner_type = str(owner_type or "customer")
        owner_id = str(owner_id or "")
        scope = str(scope or MemoryScope.LONG_TERM)
        metadata = dict(metadata or {})
        importance = max(0.0, min(1.0, float(importance or 0.5)))

        # 画像记忆：解析内容并合并更新画像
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

        # 摘要记忆：按 session_id 保存摘要文本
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

    # 检索与查询相关的长期记忆
    def recall(
        self, query: str, owner_id: str | None = None, top_k: int = 3
    ) -> list[dict[str, Any]]:
        """检索与查询相关的长期记忆。"""
        return self.retriever.retrieve(query, owner_id=owner_id, top_k=top_k)

    # 删除一条长期记忆（Milvus/本地向量）
    def delete(self, memory_id: Any) -> bool:
        """删除一条长期记忆（Milvus/本地向量）。"""
        try:
            return self.long_term.delete(str(memory_id))
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("删除记忆失败(%s): %s", memory_id, exc)
            return False

    # ------------------------------------------------------------------ 画像
    # 获取用户画像
    def get_profile(self, owner_id: str) -> dict[str, Any]:
        """获取用户画像。"""
        return self.profile.get(owner_id)

    # 更新用户画像
    def update_profile(self, owner_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        """更新用户画像。"""
        return self.profile.update(owner_id, fields)

    # ------------------------------------------------------------------ 上下文
    # 汇总四类记忆，返回上下文结构
    def build_context(self, session_id: str, query: str = "") -> dict[str, Any]:
        """汇总四类记忆，返回上下文结构。"""
        session_id = str(session_id or "")
        short_term = self.get_short_term(session_id)
        summary = self.summary.get(session_id)
        owner_id = self._infer_owner_id(short_term)
        # 有查询语句时才检索长期记忆，避免无意义开销
        long_term = self.recall(query, owner_id=owner_id, top_k=3) if query else []
        profile = self.get_profile(owner_id) if owner_id else {}
        return self.context.build(
            short_term=short_term,
            summary=summary,
            long_term=long_term,
            profile=profile,
        )

    # 把上下文转换为中文提示文本
    def build_prompt(self, session_id: str, query: str = "") -> str:
        """把上下文转换为中文提示文本。"""
        return self.context.to_prompt(self.build_context(session_id, query))

    # ------------------------------------------------------------------ 快照
    # 返回记忆体系完整快照（供 /harness/memory 与前端面板）
    def snapshot(self) -> dict[str, Any]:
        """返回记忆体系完整快照（供 /harness/memory 与前端面板）。"""
        stats = self.stats()
        # 优先从短期记忆组件取会话列表，失败时回退读取本地字典键
        try:
            sessions = self.short_term.sessions()
        except Exception:  # pragma: no cover
            sessions = sorted(getattr(self.short_term, "_local", {}))
        # 加锁读取摘要本地缓存副本
        with getattr(self.summary, "_lock", contextlib.nullcontext()):
            summary = dict(getattr(self.summary, "_local", {}))
        # 加锁读取画像本地缓存副本（逐条浅拷贝）
        with getattr(self.profile, "_lock", contextlib.nullcontext()):
            profile = {
                key: dict(value)
                for key, value in getattr(self.profile, "_local", {}).items()
            }
        # 整理长期记忆本地兜底数据为列表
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
    # 记忆体系统计（供 /harness/memory 使用）
    def stats(self) -> dict[str, Any]:
        """记忆体系统计（供 /harness/memory 使用）。"""
        # 短期/长期统计各自独立兜底，任一组件异常不影响整体返回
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
    # 从最近消息元数据推断客户 ID
    @staticmethod
    def _infer_owner_id(short_term: list[dict[str, Any]]) -> str | None:
        """从最近消息元数据推断客户 ID。"""
        # 从最新消息向前查找常见用户标识字段
        for item in reversed(short_term or []):
            metadata = item.get("metadata") or {}
            for key in ("customer_id", "owner_id", "user_id"):
                value = metadata.get(key)
                if value is not None and str(value):
                    return str(value)
        return None

    # 把画像记忆内容解析成字典
    @staticmethod
    def _profile_payload(content: Any) -> dict[str, Any]:
        """把画像记忆内容解析成字典。"""
        if isinstance(content, dict):
            return dict(content)
        text = str(content or "").strip()
        if not text:
            return {}
        # 尝试按 JSON 解析，失败则作为备注文本保存
        try:
            value = json.loads(text)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass
        return {"notes": [text]}

    # 保存长期记忆数据库元数据（当前为占位实现）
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
    # 列出长期记忆（Milvus 不可用时读取本地向量兜底）
    def list_memories(
        self, owner_id: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """列出长期记忆（Milvus 不可用时读取本地向量兜底）。"""
        items: list[dict[str, Any]] = []
        local = getattr(self.long_term, "_local", {}) or {}
        # 遍历本地兜底记录，按 owner_id 过滤并整理为统一结构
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

    # 发布记忆更新事件（失败仅告警）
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
