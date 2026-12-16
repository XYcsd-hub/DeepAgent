"""事件持久化：写入 agent_events（run_id 关联 agent_runs）。

24 表中没有通用 events 表。只有带 ``correlation_id`` 且对应 AgentRun 已存在
的事件才能落库；其余事件仅保存在事件总线/内存兜底中。
任何数据库异常都不会影响事件发布与业务流程。

职责说明：
负责事件数据的内存兜底保存与数据库持久化，提供事件条件查询能力。
实现了四个核心功能：
1. 内存兜底：所有事件先写入进程内有界队列，保证数据库不可用时仍可查询。
2. 数据库写入：按 run_id 关联 AgentRun，计算递增序号后写入 agent_events 表。
3. 熔断降级：数据库异常时暂停写入 60 秒，避免每条事件都触发连接超时。
4. 统一查询：优先查询数据库，异常或降级时回退到内存兜底数据。

核心流程：
1. 事件保存（EventRepository.save）
内存兜底与数据库写入
先把事件复制写入有界 deque 兜底队列，再在存在 correlation_id 且未处于熔断期时查询对应 AgentRun，计算 AgentEvent 最大序号加一并写入 agent_events 表。

2. 数据库熔断（EventRepository._disable_db）
异常降级保护
数据库操作抛出异常时把 _db_disabled_until 设为当前时间加 60 秒，首次异常记录 warning 日志，避免后续事件重复触发连接超时。

3. 事件查询（EventRepository.query）
数据库优先与内存回退
未处于熔断期时优先查询 agent_events 并按事件类型、run_id 过滤与倒序截断，异常时触发熔断，随后回退到内存兜底数据按条件过滤并返回。

4. 内存清理（EventRepository.clear）
测试隔离
在锁保护下清空进程内兜底事件队列。
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Any

from app.harness.event_manager.event_schema import EventDict

logger = logging.getLogger(__name__)

_FALLBACK_LIMIT = 500
_DB_RETRY_SECONDS = 60.0


# 事件仓储：负责事件入库与进程内兜底查询
class EventRepository:
    """事件仓储：agent_events 入库 + 进程内兜底查询。"""

    # 初始化内存兜底队列与数据库熔断状态
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._fallback: deque[dict[str, Any]] = deque(maxlen=_FALLBACK_LIMIT)
        self._db_disabled_until = 0.0
        self._db_warned = False

    # ------------------------------------------------------------------ 写入
    # 保存事件：先写内存兜底，再尽力写入数据库
    def save(self, event: EventDict) -> None:
        """保存事件：先写内存兜底，再尽力写 agent_events。"""
        with self._lock:
            self._fallback.append(dict(event))

        run_id = event.get("correlation_id")
        if not run_id:
            return
        if time.time() < self._db_disabled_until:
            return
        try:
            from sqlalchemy import func, select

            from app.database.postgres.connection import session_scope
            from app.database.postgres.models import AgentEvent, AgentRun

            with session_scope() as session:
                run = session.execute(
                    select(AgentRun).where(AgentRun.run_id == str(run_id))
                ).scalar_one_or_none()
                if run is None:
                    return
                next_seq = session.execute(
                    select(func.max(AgentEvent.sequence_no)).where(
                        AgentEvent.run_id == run.run_id
                    )
                ).scalar()
                payload = dict(event.get("payload") or {})
                payload.setdefault("source", event.get("source") or "system")
                if event.get("session_id"):
                    payload.setdefault("session_id", event.get("session_id"))
                payload.setdefault("event_id", event.get("id"))
                session.add(
                    AgentEvent(
                        run_id=run.run_id,
                        event_type=str(event.get("type") or "system.event"),
                        event_name=str(event.get("type") or "system.event"),
                        event_data=payload,
                        sequence_no=int(next_seq or 0) + 1,
                    )
                )
        except Exception as exc:  # pragma: no cover - 依赖数据库环境
            self._disable_db(exc)

    # 数据库不可用时熔断一段时间，避免重复连接超时
    def _disable_db(self, exc: Exception) -> None:
        """数据库不可用时熔断一段时间，避免每条事件都触发连接超时。"""
        with self._lock:
            self._db_disabled_until = time.time() + _DB_RETRY_SECONDS
            first = not self._db_warned
            self._db_warned = True
        if first:
            logger.warning("事件入库不可用，已降级为内存记录: %s", exc)

    # ------------------------------------------------------------------ 查询
    # 按条件查询事件（数据库优先，内存兜底）
    def query(
        self,
        *,
        event_type: str | None = None,
        correlation_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """查询事件（优先 agent_events，失败回退内存）。"""
        limit = max(1, int(limit or 1))
        if time.time() >= self._db_disabled_until:
            try:
                from sqlalchemy import select

                from app.database.postgres.connection import session_scope
                from app.database.postgres.models import AgentEvent

                with session_scope() as session:
                    stmt = select(AgentEvent)
                    if event_type:
                        stmt = stmt.where(AgentEvent.event_type == event_type)
                    if correlation_id:
                        stmt = stmt.where(AgentEvent.run_id == str(correlation_id))
                    stmt = stmt.order_by(AgentEvent.id.desc()).limit(limit)
                    rows = list(session.scalars(stmt))
                return [
                    {
                        "id": row.id,
                        "type": row.event_type,
                        "source": (row.event_data or {}).get("source", "system"),
                        "correlation_id": row.run_id,
                        "session_id": (row.event_data or {}).get("session_id"),
                        "payload": row.event_data or {},
                        "timestamp": (
                            row.created_at.isoformat() if row.created_at else None
                        ),
                    }
                    for row in rows
                ]
            except Exception as exc:  # pragma: no cover - 依赖数据库环境
                self._disable_db(exc)

        with self._lock:
            items = list(self._fallback)
        if event_type:
            items = [item for item in items if item.get("type") == event_type]
        if correlation_id:
            items = [
                item for item in items if item.get("correlation_id") == correlation_id
            ]
        return list(reversed(items[-limit:]))

    # 清空内存兜底数据（测试隔离用）
    def clear(self) -> None:
        """清空内存兜底数据（测试隔离用）。"""
        with self._lock:
            self._fallback.clear()


# 全局单例
event_repository = EventRepository()
