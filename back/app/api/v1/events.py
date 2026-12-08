"""事件接口：分页查询、事件详情与 SSE 实时订阅。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Generator
from typing import Annotated, Any, AsyncIterator

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.core.response import ok, page_result
from app.dependencies import Pagination, StaffUser
from app.services import monitor_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/events", tags=["事件"])


def _optional_db() -> Generator[Session | None, None, None]:
    """可选的数据库会话：引擎/驱动不可用时返回 ``None``（回退事件总线）。"""
    session: Session | None = None
    try:
        from app.database.postgres.connection import get_session_factory

        session = get_session_factory()()
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("数据库会话不可用，事件查询回退内存: %s", exc)
    try:
        yield session
    finally:
        if session is not None:
            try:
                session.close()
            except Exception:
                pass


OptionalDb = Annotated[Session | None, Depends(_optional_db)]

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
_HEARTBEAT_SECONDS = 15.0


@router.get("", summary="事件列表")
def list_events(
    db: OptionalDb,
    pagination: Pagination,
    user: StaffUser,
    event_type: str | None = Query(default=None, description="事件类型"),
    correlation_id: str | None = Query(default=None, description="关联 ID"),
    session_id: str | None = Query(default=None, description="会话 ID"),
) -> Any:
    items, total = monitor_service.list_events_from_db(
        db,
        page=pagination.page,
        page_size=pagination.page_size,
        event_type=event_type,
        correlation_id=correlation_id,
        session_id=session_id,
    )
    if total == 0:
        # 数据库不可用或暂无持久化事件时，回退到事件总线缓存
        recent = monitor_service.recent_events(limit=500)
        if event_type:
            recent = [item for item in recent if item.get("type") == event_type]
        if correlation_id:
            recent = [
                item for item in recent if item.get("correlation_id") == correlation_id
            ]
        if session_id:
            recent = [item for item in recent if item.get("session_id") == session_id]
        total = len(recent)
        start = (pagination.page - 1) * pagination.page_size
        items = recent[start : start + pagination.page_size]
    return ok(page_result(items, total, pagination.page, pagination.page_size))


@router.get("/stream", summary="事件实时订阅（SSE）")
async def stream_events(
    user: StaffUser,
    correlation_id: str | None = Query(default=None, description="仅订阅关联事件"),
) -> StreamingResponse:
    async def generator() -> AsyncIterator[str]:
        queue = monitor_service.open_event_stream(correlation_id)
        if queue is None:
            payload = monitor_service.build_sse_payload(
                {
                    "type": "error",
                    "data": {"message": "事件总线（event_bus）尚未就绪"},
                }
            )
            yield f"data: {payload}\n\n"
            return
        try:
            yield ": connected\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=_HEARTBEAT_SECONDS)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                if event is None:
                    continue
                yield f"data: {monitor_service.build_sse_payload(event)}\n\n"
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("事件流异常: %s", exc)
            payload = monitor_service.build_sse_payload(
                {"type": "error", "data": {"message": f"事件流异常: {exc}"}}
            )
            yield f"data: {payload}\n\n"
        finally:
            monitor_service.close_event_stream(queue)

    return StreamingResponse(
        generator(), media_type="text/event-stream", headers=SSE_HEADERS
    )


@router.get("/{event_id}", summary="事件详情")
def get_event(event_id: str, db: OptionalDb, user: StaffUser) -> dict[str, Any]:
    from app.database.postgres.models import AgentEvent

    if event_id.isdigit():
        try:
            row = db.get(AgentEvent, int(event_id))
            if row is not None:
                return ok(monitor_service.normalize_event(row))
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("查询事件详情失败: %s", exc)

    for item in monitor_service.recent_events(limit=500):
        if str(item.get("id")) == str(event_id):
            return ok(item)
    raise NotFoundError(f"事件不存在: {event_id}")


__all__ = ["router"]
