"""智能客服对话接口：会话管理、对话补全与 SSE 流式响应。"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import Generator
from datetime import datetime, timezone
from typing import Annotated, Any, AsyncIterator

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.constants import Roles
from app.core.response import ok, page_result
from app.dependencies import CurrentUser, Pagination, user_roles
from app.schemas.chat import ChatRequest, ConversationCreate
from app.services import chat_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["智能客服"])


def _optional_db() -> Generator[Session | None, None, None]:
    """可选的数据库会话：引擎/驱动不可用时返回 ``None``，由服务层降级。"""
    session: Session | None = None
    try:
        from app.database.postgres.connection import get_session_factory

        session = get_session_factory()()
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("数据库会话不可用，对话数据降级到内存: %s", exc)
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


def _sse_response(source: AsyncIterator[dict[str, Any]]) -> StreamingResponse:
    """把事件异步迭代器包装成带心跳的 SSE 响应。"""

    async def event_generator() -> AsyncIterator[str]:
        queue: asyncio.Queue[Any] = asyncio.Queue()
        finished = object()

        async def producer() -> None:
            try:
                async for event in source:
                    await queue.put(event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # pragma: no cover - 依赖环境
                logger.warning("SSE 生产者异常: %s", exc)
                await queue.put(
                    {
                        "type": "error",
                        "data": {"message": f"流式处理失败: {exc}"},
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                )
            finally:
                await queue.put(finished)

        task = asyncio.create_task(producer())
        try:
            yield ": connected\n\n"
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=_HEARTBEAT_SECONDS)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                if item is finished:
                    break
                if not isinstance(item, dict):
                    item = {"type": "message", "data": {"content": str(item)}}
                item.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
                payload = json.dumps(item, ensure_ascii=False, default=str)
                yield f"data: {payload}\n\n"
        except asyncio.CancelledError:
            raise
        finally:
            task.cancel()
            with contextlib.suppress(BaseException):
                await task

    return StreamingResponse(
        event_generator(), media_type="text/event-stream", headers=SSE_HEADERS
    )


# ---------------------------------------------------------------------------
# 会话管理
# ---------------------------------------------------------------------------
@router.post("/conversations", summary="创建会话")
def create_conversation(
    payload: ConversationCreate, db: OptionalDb, user: CurrentUser
) -> dict[str, Any]:
    return ok(chat_service.create_conversation(db, payload, user))


@router.get("/conversations", summary="会话列表")
def list_conversations(
    db: OptionalDb,
    pagination: Pagination,
    user: CurrentUser,
    status: str | None = Query(default=None, description="会话状态"),
    customer_id: int | None = Query(default=None, description="客户主键"),
) -> Any:
    own_user_id = None
    if not (set(user_roles(user)) & set(Roles.STAFF)):
        own_user_id = user.id
    items, total = chat_service.list_conversations(
        db,
        pagination.page,
        pagination.page_size,
        status=status,
        customer_id=customer_id,
        user_id=own_user_id,
    )
    return ok(page_result(items, total, pagination.page, pagination.page_size))


@router.get("/conversations/{conversation_id}", summary="会话详情")
def get_conversation(
    conversation_id: int, db: OptionalDb, user: CurrentUser
) -> dict[str, Any]:
    conversation = chat_service.get_conversation(db, conversation_id)
    chat_service.assert_conversation_access(user, conversation)
    return ok(conversation)


@router.get("/conversations/{conversation_id}/messages", summary="会话消息列表")
def list_messages(
    conversation_id: int,
    db: OptionalDb,
    user: CurrentUser,
    limit: int = Query(default=200, ge=1, le=1000, description="最大条数"),
) -> dict[str, Any]:
    conversation = chat_service.get_conversation(db, conversation_id)
    chat_service.assert_conversation_access(user, conversation)
    messages = chat_service.list_messages(db, conversation_id, limit=limit)
    return ok(messages)


@router.delete("/conversations/{conversation_id}", summary="关闭会话")
def close_conversation(
    conversation_id: int, db: OptionalDb, user: CurrentUser
) -> dict[str, Any]:
    conversation = chat_service.get_conversation(db, conversation_id)
    chat_service.assert_conversation_access(user, conversation)
    return ok(chat_service.close_conversation(db, conversation_id))


# ---------------------------------------------------------------------------
# 对话
# ---------------------------------------------------------------------------
@router.post("/completions", summary="对话补全（非流式）")
async def completions(
    payload: ChatRequest, db: OptionalDb, user: CurrentUser
) -> dict[str, Any]:
    result = await chat_service.complete(db, payload, user)
    return ok(result)


@router.post("/stream", summary="流式对话（SSE）")
async def stream_post(
    payload: ChatRequest, db: OptionalDb, user: CurrentUser
) -> StreamingResponse:
    chat_service.prevalidate_chat_request(db, payload, user)
    return _sse_response(chat_service.stream_events(payload, user, db))


@router.get("/stream", summary="流式对话（GET + SSE）")
async def stream_get(
    db: OptionalDb,
    user: CurrentUser,
    message: str = Query(..., min_length=1, description="用户消息"),
    session_id: str | None = Query(default=None, description="会话标识"),
    conversation_id: int | None = Query(default=None, description="会话主键"),
    customer_id: int | None = Query(default=None, description="客户主键"),
) -> StreamingResponse:
    payload = ChatRequest(
        message=message,
        session_id=session_id,
        conversation_id=conversation_id,
        customer_id=customer_id,
    )
    chat_service.prevalidate_chat_request(db, payload, user)
    return _sse_response(chat_service.stream_events(payload, user, db))


__all__ = ["router"]
