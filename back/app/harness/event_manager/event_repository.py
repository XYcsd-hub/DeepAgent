"""事件持久化：写入 agent_events（run_id 关联 agent_runs）。

24 表中没有通用 events 表。只有带 ``correlation_id`` 且对应 AgentRun 已存在
的事件才能落库；其余事件仅保存在事件总线/内存兜底中。
任何数据库异常都不会影响事件发布与业务流程。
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


class EventRepository:
    """事件仓储：agent_events 入库 + 进程内兜底查询。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._fallback: deque[dict[str, Any]] = deque(maxlen=_FALLBACK_LIMIT)
        self._db_disabled_until = 0.0
        self._db_warned = False

    # ------------------------------------------------------------------ 写入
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

    def _disable_db(self, exc: Exception) -> None:
        """数据库不可用时熔断一段时间，避免每条事件都触发连接超时。"""
        with self._lock:
            self._db_disabled_until = time.time() + _DB_RETRY_SECONDS
            first = not self._db_warned
            self._db_warned = True
        if first:
            logger.warning("事件入库不可用，已降级为内存记录: %s", exc)

    # ------------------------------------------------------------------ 查询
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

    def clear(self) -> None:
        """清空内存兜底数据（测试隔离用）。"""
        with self._lock:
            self._fallback.clear()


# 全局单例
event_repository = EventRepository()
