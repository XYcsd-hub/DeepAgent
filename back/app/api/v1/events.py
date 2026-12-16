"""事件接口模块：提供事件分页查询、事件详情与 SSE 实时订阅。

实现了三个核心功能：
1. 事件查询：支持按事件类型、关联 ID、会话 ID 过滤，分页返回事件列表。
2. 内存回退：数据库不可用或暂无持久化事件时，自动回退到事件总线内存缓存。
3. 实时订阅：通过 SSE 长连接推送事件，支持按关联 ID 过滤，并带心跳保活。

接口分组：
1. 列表与详情：GET /events、GET /events/{event_id}
2. 实时订阅：GET /events/stream

说明：实时订阅与详情接口仅对员工角色（StaffUser）开放。

核心流程：
1. 可选数据库依赖（_optional_db）
数据库降级入口
尝试创建数据库 Session，失败时返回 None，由服务层回退到事件总线内存缓存。

2. 事件列表（list_events）
分页查询与内存回退
要求 StaffUser 登录态，调用 monitor_service.list_events_from_db 分页查询；结果为 0 时回退 recent_events 并按条件过滤、手动分页。

3. 实时订阅（stream_events）
SSE 事件推送
调用 monitor_service.open_event_stream 获取事件队列，异步读取事件并以 SSE data 行输出，超时发送心跳，结束时 close_event_stream 释放订阅。

4. 事件详情（get_event）
数据库优先查询
要求 StaffUser，按 ID 优先从 AgentEvent 表读取并 normalize_event，未命中则遍历内存缓存，仍不存在时抛出 NotFoundError。
"""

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


# 可选数据库会话依赖：不可用时返回 None，由服务层回退事件总线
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


# 可选数据库会话类型别名
OptionalDb = Annotated[Session | None, Depends(_optional_db)]

# SSE 响应头：禁用缓存与代理缓冲
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
# 心跳间隔（秒）
_HEARTBEAT_SECONDS = 15.0


# 事件列表接口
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
        # 在内存中按过滤条件筛选事件
        if event_type:
            recent = [item for item in recent if item.get("type") == event_type]
        if correlation_id:
            recent = [
                item for item in recent if item.get("correlation_id") == correlation_id
            ]
        if session_id:
            recent = [item for item in recent if item.get("session_id") == session_id]
        total = len(recent)
        # 手动计算分页切片
        start = (pagination.page - 1) * pagination.page_size
        items = recent[start : start + pagination.page_size]
    return ok(page_result(items, total, pagination.page, pagination.page_size))


# 事件实时订阅接口（SSE）
@router.get("/stream", summary="事件实时订阅（SSE）")
async def stream_events(
    user: StaffUser,
    correlation_id: str | None = Query(default=None, description="仅订阅关联事件"),
) -> StreamingResponse:
    # SSE 事件生成器：从事件总线队列读取事件并转发给客户端
    async def generator() -> AsyncIterator[str]:
        queue = monitor_service.open_event_stream(correlation_id)
        if queue is None:
            # 事件总线尚未就绪时返回错误事件并结束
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
                    # 等待事件，超时发送心跳注释行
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
            # 连接结束时关闭事件流并释放订阅
            monitor_service.close_event_stream(queue)

    return StreamingResponse(
        generator(), media_type="text/event-stream", headers=SSE_HEADERS
    )


# 事件详情接口：优先查数据库，未命中再查内存事件缓存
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

    # 数据库未找到时回退到最近事件内存缓存
    for item in monitor_service.recent_events(limit=500):
        if str(item.get("id")) == str(event_id):
            return ok(item)
    raise NotFoundError(f"事件不存在: {event_id}")


__all__ = ["router"]
