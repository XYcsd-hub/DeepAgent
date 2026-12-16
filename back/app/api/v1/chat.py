"""智能客服对话接口模块：提供会话管理、对话补全与 SSE 流式响应。

实现了四个核心功能：
1. 会话管理：创建会话、分页查询会话列表、查看会话详情与消息列表、关闭会话。
2. 权限隔离：普通客户只能查看自己的会话，员工角色可跨客户查看。
3. 对话补全：非流式同步返回 Agent 生成的回复结果。
4. 流式对话：通过 SSE（Server-Sent Events）实时推送思考、工具调用与回复事件，并带心跳保活。

接口分组：
1. 会话接口：POST/GET /chat/conversations、GET/DELETE /chat/conversations/{conversation_id}、GET /chat/conversations/{conversation_id}/messages
2. 对话接口：POST /chat/completions、POST /chat/stream、GET /chat/stream

说明：数据库不可用时自动降级为内存会话，保证本地无依赖也能调试对话功能。

核心流程：
1. 可选数据库依赖（_optional_db）
会话降级入口
尝试创建数据库 Session，失败时返回 None，由服务层降级到内存会话，保证无数据库环境可调试。

2. 会话管理（create_conversation / list_conversations / get_conversation / list_messages / close_conversation）
会话 CRUD 与权限隔离
依赖 CurrentUser 获取当前用户；列表接口对非员工强制按本人过滤，详情/消息/关闭接口调用 chat_service.assert_conversation_access 校验访问权限。

3. 非流式对话（completions）
同步回复
接收 ChatRequest，调用 chat_service.complete 获取 Agent 生成结果并以统一响应返回。

4. 流式对话（stream_post / stream_get）
SSE 实时推送
先调用 chat_service.prevalidate_chat_request 校验请求与权限，再通过 _sse_response 将 chat_service.stream_events 包装为带心跳的 SSE 响应。

5. SSE 包装（_sse_response）
事件流格式转换
在异步生成器中消费业务事件队列，按 SSE data 行输出 JSON 事件，超时发送心跳注释行并在结束时取消生产者任务。
"""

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


# 可选的数据库会话依赖：数据库不可用时返回 None，由服务层做内存降级
def _optional_db() -> Generator[Session | None, None, None]:
    """可选的数据库会话：引擎/驱动不可用时返回 ``None``，由服务层降级。"""
    session: Session | None = None
    try:
        # 延迟导入，避免数据库依赖缺失时影响模块加载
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


# 可选数据库会话类型别名
OptionalDb = Annotated[Session | None, Depends(_optional_db)]

# SSE 响应头：禁用缓存与代理缓冲，保持长连接
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
# SSE 心跳间隔（秒）：无事件时定期发送注释行避免连接被中间层断开
_HEARTBEAT_SECONDS = 15.0


# 把事件异步迭代器包装为带心跳的 SSE StreamingResponse
def _sse_response(source: AsyncIterator[dict[str, Any]]) -> StreamingResponse:
    """把事件异步迭代器包装成带心跳的 SSE 响应。"""

    # SSE 事件生成器：边消费业务事件、边按 SSE 格式输出
    async def event_generator() -> AsyncIterator[str]:
        queue: asyncio.Queue[Any] = asyncio.Queue()
        finished = object()  # 结束哨兵对象，用于通知消费循环退出

        # 生产者协程：异步拉取业务事件并放入队列
        async def producer() -> None:
            try:
                async for event in source:
                    await queue.put(event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # pragma: no cover - 依赖环境
                logger.warning("SSE 生产者异常: %s", exc)
                # 业务流异常时输出错误事件，而不是直接断开连接
                await queue.put(
                    {
                        "type": "error",
                        "data": {"message": f"流式处理失败: {exc}"},
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                )
            finally:
                # 无论成功与否都放入结束哨兵，通知消费者退出
                await queue.put(finished)

        task = asyncio.create_task(producer())
        try:
            # 先发送 SSE 注释行，告知客户端连接已建立
            yield ": connected\n\n"
            while True:
                try:
                    # 等待队列事件，超时则发送心跳
                    item = await asyncio.wait_for(queue.get(), timeout=_HEARTBEAT_SECONDS)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                if item is finished:
                    break
                # 兼容非字典事件，统一包装为 message 事件
                if not isinstance(item, dict):
                    item = {"type": "message", "data": {"content": str(item)}}
                item.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
                # 序列化为 JSON 并以 SSE data 行输出
                payload = json.dumps(item, ensure_ascii=False, default=str)
                yield f"data: {payload}\n\n"
        except asyncio.CancelledError:
            raise
        finally:
            # 客户端断开或结束时取消生产者任务并等待其收尾
            task.cancel()
            with contextlib.suppress(BaseException):
                await task

    return StreamingResponse(
        event_generator(), media_type="text/event-stream", headers=SSE_HEADERS
    )


# ---------------------------------------------------------------------------
# 会话管理
# ---------------------------------------------------------------------------
# 创建会话接口
@router.post("/conversations", summary="创建会话")
def create_conversation(
    payload: ConversationCreate, db: OptionalDb, user: CurrentUser
) -> dict[str, Any]:
    return ok(chat_service.create_conversation(db, payload, user))


# 会话列表接口（普通客户仅能看到自己的会话）
@router.get("/conversations", summary="会话列表")
def list_conversations(
    db: OptionalDb,
    pagination: Pagination,
    user: CurrentUser,
    status: str | None = Query(default=None, description="会话状态"),
    customer_id: int | None = Query(default=None, description="客户主键"),
) -> Any:
    own_user_id = None
    # 非员工角色强制按当前用户过滤，防止越权查看他人会话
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


# 会话详情接口
@router.get("/conversations/{conversation_id}", summary="会话详情")
def get_conversation(
    conversation_id: int, db: OptionalDb, user: CurrentUser
) -> dict[str, Any]:
    conversation = chat_service.get_conversation(db, conversation_id)
    # 校验当前用户是否有权访问该会话
    chat_service.assert_conversation_access(user, conversation)
    return ok(conversation)


# 会话消息列表接口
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


# 关闭会话接口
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
# 非流式对话补全接口
@router.post("/completions", summary="对话补全（非流式）")
async def completions(
    payload: ChatRequest, db: OptionalDb, user: CurrentUser
) -> dict[str, Any]:
    result = await chat_service.complete(db, payload, user)
    return ok(result)


# 流式对话接口（POST 请求体）
@router.post("/stream", summary="流式对话（SSE）")
async def stream_post(
    payload: ChatRequest, db: OptionalDb, user: CurrentUser
) -> StreamingResponse:
    # 先校验请求与权限，再建立 SSE 流（校验失败直接返回普通错误响应）
    chat_service.prevalidate_chat_request(db, payload, user)
    return _sse_response(chat_service.stream_events(payload, user, db))


# 流式对话接口（GET 查询参数，便于浏览器 EventSource 直接连接）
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
