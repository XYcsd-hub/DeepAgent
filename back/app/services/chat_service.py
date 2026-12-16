"""智能客服对话服务。

职责：会话/消息的持久化（数据库不可用时降级到进程内存储）、调用
``SupervisorAgent`` 完成一次性对话与流式对话，并负责 SSE 事件源的产出。
底层 Agent/Harness 组件按需延迟导入，缺失时不影响本模块导入。

核心业务流程：
1. 会话范围校验：根据当前用户与请求中的会话/客户信息，校验归属与访问权限。
2. 会话管理：创建、分页查询、查看详情、关闭会话，数据库不可用时读写进程内会话。
3. 消息落库：将用户消息、助手回复（含工具调用与元数据）写入 messages 表或内存。
4. 对话执行：
   - 非流式：调用 AgentRunner 执行一次完整对话，失败时返回降级回复；
   - 流式：以异步生成器产出 SSE 事件，实时转发 message/done/error 事件。
5. 幂等保护：支持 idempotency_key，重复请求可重放首次结果或提示处理中。
6. 事件发布：对话完成后向事件管理器发布 message.created 事件。

核心流程：
1. 会话范围校验（_resolve_chat_scope / assert_conversation_access / prevalidate_chat_request）
确认访问权限
结合请求中的 conversation_id/session_id/customer_id 与当前用户角色，校验会话归属与客户归属；非员工用户只能访问本人会话与客户数据。

2. 会话与消息管理（create_conversation / list_conversations / get_conversation / list_messages / close_conversation / persist_message）
读写会话数据
优先读写 conversations 与 messages 表，database_ready 探测数据库不可用时降级到 _memory_conversations 与 _memory_messages，消息按 message_no 递增写入并记录工具调用元数据。

3. 非流式对话（complete / _ensure_conversation）
执行完整对话
用 _ensure_conversation 自动建会话，经 idempotency_store.begin 做幂等检查，写入用户消息与 agent_runs 运行记录，调用 agent_runner.run 执行，失败时通过 _fallback_result 返回降级回复并持久化助手消息。

4. 流式对话（stream_events / _normalize_stream_event）
产出 SSE 事件流
幂等命中时直接产出提示与 done 事件；未命中时消费 agent_runner.stream 的异步事件流，规范化后透传 message/done/error 事件，结束时回写运行记录与幂等结果并持久化助手回复。

5. 事件发布（_load_event_manager）
广播消息事件
非流式对话完成后尝试向 event_manager.publish 发布 message.created 事件，包含会话、意图与答案长度，发布失败静默忽略。
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from itertools import count
from typing import Any, AsyncIterator

from sqlalchemy import func, select, text

from app.core.constants import Roles
from app.core.exceptions import (
    BusinessError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.database.postgres.connection import session_scope
from app.database.postgres.models import Conversation, Message
from app.dependencies import user_roles
from app.schemas.chat import ChatRequest, ConversationCreate, ConversationOut, MessageOut

# 数据库不可达时让 psycopg 快速失败（默认会一直等待），保证降级路径可控。
os.environ.setdefault("PGCONNECT_TIMEOUT", "2")

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 内存降级存储（无数据库时使用，保证对话功能可用）
# ---------------------------------------------------------------------------
_memory_lock = threading.Lock()
_memory_conversations: dict[int, dict[str, Any]] = {}
_memory_messages: dict[int, list[dict[str, Any]]] = {}
_memory_conversation_seq = count(1)
_memory_message_seq = count(1)

# 数据库可用性探测缓存，避免每次请求都等待连接超时
_DB_CHECK_TTL = 15.0
_db_state: bool | None = None
_db_checked_at = 0.0


# 探测数据库是否可用
def database_ready(force: bool = False) -> bool:
    """探测数据库是否可用（带 TTL 缓存），不可用时调用方应走降级逻辑。"""
    global _db_state, _db_checked_at
    now = time.monotonic()
    # 缓存未过期时直接复用上次探测结果，避免每次请求都等待连接超时
    if not force and _db_state is not None and (now - _db_checked_at) < _DB_CHECK_TTL:
        return _db_state
    _db_checked_at = now
    try:
        with session_scope() as session:
            session.execute(text("SELECT 1"))
        _db_state = True
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("数据库不可用，对话数据降级到内存存储: %s", exc)
        _db_state = False
    return _db_state


# 获取当前 UTC 时间
def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# 获取 ISO 格式的当前时间字符串
def _iso_now() -> str:
    return _utcnow().isoformat()


# 生成新的会话标识
def _make_session_id() -> str:
    return f"conv-{_utcnow():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:8]}"


# 判断用户是否为内部员工（管理员/主管/客服/工单处理员）
def _is_staff(user: Any) -> bool:
    return bool(set(user_roles(user)) & set(Roles.STAFF))


# 计算用户的有效角色（按权限从高到低取第一个匹配项）
def _effective_role(user: Any) -> str:
    """按最高权限角色返回工具执行角色；未知角色按 customer 处理。"""
    roles = set(user_roles(user))
    for role in (
        Roles.ADMIN,
        Roles.SUPERVISOR,
        Roles.AGENT,
        Roles.TICKET_HANDLER,
        Roles.CUSTOMER,
    ):
        if role in roles:
            return role
    return Roles.CUSTOMER


# 解析并校验会话/客户访问范围
def _resolve_chat_scope(
    db: Any, request: ChatRequest, user: Any
) -> tuple[str, int | None, int | None, str]:
    """解析并校验会话/客户范围，返回 (session_id, conversation_id, customer_id, role)。

    非 staff 用户只能使用自己的会话与客户数据；无法校验时按拒绝处理。
    """
    session_id, conversation_id = resolve_session(request)
    role = _effective_role(user)

    conversation = None
    if conversation_id is not None:
        # 指定了会话 ID：必须能校验会话归属，数据库不可用时拒绝
        if db is None:
            raise ForbiddenError("无法校验会话归属")
        conversation = get_conversation(db, conversation_id)
        assert_conversation_access(user, conversation)
    elif db is not None and request.session_id:
        # 复用已存在的 session_id 时先做归属校验，避免接入他人会话。
        existing = db.execute(
            select(Conversation).where(Conversation.session_id == session_id)
        ).scalar_one_or_none()
        if existing is not None:
            conversation = ConversationOut.model_validate(existing)
            assert_conversation_access(user, conversation)
            conversation_id = existing.id

    customer_id = request.customer_id
    if conversation is not None:
        if customer_id is None:
            customer_id = conversation.customer_id
        elif not _is_staff(user) and customer_id != conversation.customer_id:
            raise ForbiddenError("会话与客户不匹配")

    if not _is_staff(user):
        # 非员工用户只能绑定自己的客户数据
        own_customer_id = None
        if db is not None:
            from app.services.customer_service import CustomerService

            own_customer_id = CustomerService(db).get_customer_id_for_user(user)
        if customer_id is not None and customer_id != own_customer_id:
            raise ForbiddenError("只能访问自己的客户数据")
        customer_id = own_customer_id

    return session_id, conversation_id, customer_id, role


# 建立 SSE 流之前的准入校验
def prevalidate_chat_request(db: Any, request: ChatRequest, user: Any) -> None:
    """在建立 SSE 流之前校验会话/客户范围，保证越权返回标准 403。"""
    _resolve_chat_scope(db, request, user)


# 会话标题最大字符数
_TITLE_MAX_CHARS = 40


# 用首条用户消息生成会话标题
def _make_title(message: str | None, limit: int = _TITLE_MAX_CHARS) -> str:
    """把首条用户消息压缩为会话标题：折叠空白并截断。"""
    text = " ".join(str(message or "").split())
    return text[: max(1, int(limit))]


# 回填空白的会话标题
def _backfill_title(db: Any, conversation_id: int | None, message: str | None) -> None:
    """会话标题为空时，用首条用户消息回填；失败不影响对话。"""
    title = _make_title(message)
    if db is None or conversation_id is None or not title:
        return
    try:
        conversation = db.get(Conversation, conversation_id)
        # 已有标题时不覆盖
        if conversation is None or (conversation.title or "").strip():
            return
        conversation.title = title
        db.commit()
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("回填会话标题失败（已忽略）: %s", exc)
        try:
            db.rollback()
        except Exception:
            pass


# 确保会话存在（不存在则自动创建）
def _ensure_conversation(
    db: Any,
    user: Any,
    session_id: str,
    conversation_id: int | None,
    customer_id: int | None,
    message: str | None = None,
) -> tuple[str, int | None, int | None]:
    """未指定会话时自动创建，保证用户/助手消息可落库。

    仅在数据库可用且已登录时启用；创建失败不影响对话本身。
    若 session_id 已被他人占用，会在此处抛出 ``ForbiddenError``。
    新建或空标题会话会用首条用户消息作为标题。
    """
    if conversation_id is not None:
        _backfill_title(db, conversation_id, message)
        return session_id, conversation_id, customer_id
    if db is None:
        return session_id, conversation_id, customer_id
    if getattr(user, "id", None) is None:
        return session_id, conversation_id, customer_id
    try:
        created = create_conversation(
            db,
            ConversationCreate(
                session_id=session_id,
                customer_id=customer_id,
                title=_make_title(message) or None,
            ),
            user,
        )
        return (
            created.session_id,
            created.id,
            customer_id if customer_id is not None else created.customer_id,
        )
    except ConflictError:
        # 并发/重试导致 session_id 已存在：复用已有会话并校验归属。
        existing = None
        try:
            existing = db.execute(
                select(Conversation).where(
                    Conversation.session_id == session_id
                )
            ).scalar_one_or_none()
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("查询已存在会话失败: %s", exc)
        if existing is None:
            return session_id, None, customer_id
        assert_conversation_access(user, ConversationOut.model_validate(existing))
        _backfill_title(db, existing.id, message)
        return (
            existing.session_id,
            existing.id,
            customer_id if customer_id is not None else existing.customer_id,
        )
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("自动创建会话失败（不影响对话）: %s", exc)
        return session_id, conversation_id, customer_id


# 把对话角色映射为消息发送者类型
def _sender_type(role: str) -> str:
    return {
        "user": "user",
        "assistant": "agent",
        "system": "system",
        "tool": "tool",
    }.get(role, role)


# 校验会话访问权限
def assert_conversation_access(user: Any, conversation: ConversationOut) -> None:
    """非 staff 用户只能访问自己的会话。"""
    if user is None:
        return
    if _is_staff(user):
        return
    if conversation.user_id != getattr(user, "id", None):
        raise ForbiddenError("只能访问自己的会话")


# 延迟加载 SupervisorAgent
def _load_supervisor() -> Any:
    """延迟导入 SupervisorAgent，避免并行开发期导入失败。"""
    try:
        from app.agents.supervisor.supervisor_agent import get_supervisor_agent

        return get_supervisor_agent()
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("SupervisorAgent 尚不可用: %s", exc)
        return None


# 延迟加载事件管理器
def _load_event_manager() -> Any:
    try:
        from app.harness.event_manager import event_manager

        return event_manager
    except Exception:
        try:
            from app.harness.event_manager.event_manager import event_manager

            return event_manager
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.debug("event_manager 尚不可用: %s", exc)
            return None


# ---------------------------------------------------------------------------
# 会话
# ---------------------------------------------------------------------------
# 解析请求中的会话标识
def resolve_session(request: ChatRequest) -> tuple[str, int | None]:
    """解析会话标识：优先 ``conversation_id``（session_id = ``conv:{id}``）。"""
    if request.conversation_id is not None:
        return f"conv:{request.conversation_id}", request.conversation_id
    if request.session_id:
        return request.session_id, None
    return f"session-{uuid.uuid4().hex[:12]}", None


# 创建会话
def create_conversation(db: Any, payload: ConversationCreate, user: Any = None) -> ConversationOut:
    """创建会话：优先写数据库，失败时返回内存会话。

    conversations.user_id 为必填字段，因此创建会话必须登录；非 staff 用户
    只能把会话创建到自己名下。
    """
    current_user_id = getattr(user, "id", None)
    if user is not None and _is_staff(user):
        # staff 可为指定用户创建会话；未指定则归属自己
        user_id = payload.user_id or current_user_id
    else:
        # 普通用户只能把会话创建到自己名下
        user_id = current_user_id or payload.user_id
    if user_id is None:
        raise BusinessError("创建会话需要登录用户")

    customer_id = payload.customer_id
    if user is not None and not _is_staff(user):
        own_customer_id = None
        if db is not None:
            from app.services.customer_service import CustomerService

            own_customer_id = CustomerService(db).get_customer_id_for_user(user)
        if customer_id is not None and customer_id != own_customer_id:
            raise ForbiddenError("只能为自己的客户创建会话")
        customer_id = own_customer_id

    now = _utcnow()
    data = {
        "session_id": (payload.session_id or "").strip() or _make_session_id(),
        "customer_id": customer_id,
        "user_id": user_id,
        "channel": payload.channel or "web",
        "title": payload.title,
        "status": "active",
        "started_at": now,
        "ended_at": None,
    }

    # 优先写入数据库，写库失败则降级到进程内存储
    if database_ready():
        try:
            existing = db.execute(
                select(Conversation).where(
                    Conversation.session_id == data["session_id"]
                )
            ).scalar_one_or_none()
            if existing is not None:
                raise ConflictError(f"会话标识已存在: {data['session_id']}")
            conversation = Conversation(**data)
            db.add(conversation)
            db.commit()
            db.refresh(conversation)
            return ConversationOut.model_validate(conversation)
        except ConflictError:
            raise
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("创建会话写库失败，使用内存会话: %s", exc)
            try:
                db.rollback()
            except Exception:
                pass

    with _memory_lock:
        conversation_id = next(_memory_conversation_seq)
        item = {
            "id": conversation_id,
            **data,
            "created_at": now,
            "updated_at": now,
        }
        _memory_conversations[conversation_id] = item
        _memory_messages.setdefault(conversation_id, [])
    logger.info("创建内存会话成功: %s", data["session_id"])
    return ConversationOut.model_validate(item)


# 分页查询会话列表
def list_conversations(
    db: Any,
    page: int = 1,
    page_size: int = 10,
    *,
    status: str | None = None,
    customer_id: int | None = None,
    user_id: int | None = None,
) -> tuple[list[ConversationOut], int]:
    """分页查询会话列表（数据库不可用时读取内存会话）。"""
    # 数据库可用时优先查询数据库
    if database_ready():
        try:
            conditions = []
            if status:
                conditions.append(Conversation.status == status)
            if customer_id is not None:
                conditions.append(Conversation.customer_id == customer_id)
            if user_id is not None:
                conditions.append(Conversation.user_id == user_id)
            stmt = select(Conversation)
            count_stmt = select(func.count()).select_from(Conversation)
            for condition in conditions:
                stmt = stmt.where(condition)
                count_stmt = count_stmt.where(condition)
            total = db.execute(count_stmt).scalar_one()
            stmt = (
                stmt.order_by(Conversation.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            rows = db.execute(stmt).scalars().all()
            return [ConversationOut.model_validate(row) for row in rows], int(total)
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("查询会话列表失败，使用内存数据: %s", exc)

    # 降级：在内存会话中执行同样的筛选与分页
    with _memory_lock:
        items = list(_memory_conversations.values())
    if status:
        items = [item for item in items if item.get("status") == status]
    if customer_id is not None:
        items = [item for item in items if item.get("customer_id") == customer_id]
    if user_id is not None:
        items = [item for item in items if item.get("user_id") == user_id]
    items.sort(key=lambda item: item.get("id", 0), reverse=True)
    total = len(items)
    start = (page - 1) * page_size
    page_items = [ConversationOut.model_validate(item) for item in items[start : start + page_size]]
    return page_items, total


# 按主键获取会话
def get_conversation(db: Any, conversation_id: int) -> ConversationOut:
    """按主键获取会话，不存在时抛 ``NotFoundError``。"""
    if database_ready():
        try:
            conversation = db.get(Conversation, conversation_id)
            if conversation is not None:
                return ConversationOut.model_validate(conversation)
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("查询会话详情失败，使用内存数据: %s", exc)

    with _memory_lock:
        item = _memory_conversations.get(conversation_id)
    if item is None:
        raise NotFoundError(f"会话不存在: {conversation_id}")
    return ConversationOut.model_validate(item)


# 查询会话消息
def list_messages(db: Any, conversation_id: int, limit: int = 200) -> list[MessageOut]:
    """查询会话消息（按时间正序）。"""
    if database_ready():
        try:
            stmt = (
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.message_no.asc())
                .limit(max(limit, 1))
            )
            rows = db.execute(stmt).scalars().all()
            if rows:
                return [MessageOut.model_validate(row) for row in rows]
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("查询会话消息失败，使用内存数据: %s", exc)

    with _memory_lock:
        items = list(_memory_messages.get(conversation_id, []))
    return [MessageOut.model_validate(item) for item in items[: max(limit, 1)]]


# 关闭会话
def close_conversation(db: Any, conversation_id: int) -> dict[str, Any]:
    """关闭会话。"""
    if database_ready():
        try:
            conversation = db.get(Conversation, conversation_id)
            if conversation is not None:
                conversation.status = "closed"
                conversation.ended_at = _utcnow()
                db.commit()
                return {
                    "id": conversation.id,
                    "session_id": conversation.session_id,
                    "status": conversation.status,
                }
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("关闭会话写库失败，尝试内存数据: %s", exc)
            try:
                db.rollback()
            except Exception:
                pass

    with _memory_lock:
        item = _memory_conversations.get(conversation_id)
        if item is not None:
            item["status"] = "closed"
            item["ended_at"] = _utcnow()
            item["updated_at"] = _utcnow()
            return {
                "id": item["id"],
                "session_id": item["session_id"],
                "status": item["status"],
            }
    raise NotFoundError(f"会话不存在: {conversation_id}")


# ---------------------------------------------------------------------------
# 消息落库（失败忽略）
# ---------------------------------------------------------------------------
# 持久化单条消息（落库失败时忽略）
def persist_message(
    conversation_id: int | None,
    role: str,
    content: str | None,
    *,
    meta: dict[str, Any] | None = None,
    tool_calls: list[Any] | None = None,
    sender_id: int | None = None,
) -> None:
    """把消息写入 messages 表或内存存储；任何失败都只记录日志。"""
    if conversation_id is None:
        return

    metadata = dict(meta or {})
    if tool_calls:
        metadata["tool_calls"] = tool_calls

    if database_ready():
        try:
            with session_scope() as session:
                conversation = session.get(Conversation, conversation_id)
                if conversation is None:
                    return
                # 取当前会话最大消息序号，新消息序号递增
                max_no = session.execute(
                    select(func.max(Message.message_no)).where(
                        Message.conversation_id == conversation_id
                    )
                ).scalar()
                session.add(
                    Message(
                        conversation_id=conversation_id,
                        message_no=int(max_no or 0) + 1,
                        sender_type=_sender_type(role),
                        sender_id=sender_id,
                        role=role,
                        content=content or "",
                        content_type="text",
                        extra_metadata=metadata,
                    )
                )
            return
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("消息落库失败（已忽略）: %s", exc)
            return

    # 降级：写入进程内消息列表
    with _memory_lock:
        if conversation_id not in _memory_conversations:
            return
        message_id = next(_memory_message_seq)
        messages = _memory_messages.setdefault(conversation_id, [])
        item = {
            "id": message_id,
            "conversation_id": conversation_id,
            "message_no": len(messages) + 1,
            "sender_type": _sender_type(role),
            "sender_id": sender_id,
            "role": role,
            "content": content or "",
            "content_type": "text",
            "extra_metadata": metadata,
            "created_at": _utcnow(),
        }
        messages.append(item)
        _memory_conversations[conversation_id]["updated_at"] = item["created_at"]


# ---------------------------------------------------------------------------
# 对话补全 / 流式对话
# ---------------------------------------------------------------------------
# 生成 Agent 不可用时的降级回复
def _fallback_result(session_id: str, elapsed_ms: float, error: str) -> dict[str, Any]:
    return {
        "answer": "抱歉，智能客服核心（SupervisorAgent）暂不可用，请稍后再试。",
        "intent": "system_error",
        "plan": [],
        "tool_calls": [],
        "session_id": session_id,
        "task_no": None,
        "elapsed_ms": round(elapsed_ms, 2),
        "degraded": True,
        "error": error,
    }


# 执行一次完整的非流式对话
async def complete(db: Any, request: ChatRequest, user: Any = None) -> dict[str, Any]:
    """执行一次完整对话（非流式），并尽力把消息落库。"""
    session_id, conversation_id, customer_id, role = _resolve_chat_scope(
        db, request, user
    )
    started = time.perf_counter()

    from app.services.idempotency import idempotency_store

    # 幂等检查：同一幂等键已有结果时直接重放，仍在处理中则返回冲突
    idem_key = str(request.idempotency_key or "").strip()
    idem_user = getattr(user, "id", None) or "anon"
    if idem_key:
        cached = idempotency_store.begin(idem_key, idem_user)
        if cached is not None:
            if cached.get("status") == "running":
                raise ConflictError("相同请求正在处理中，请稍后重试")
            return {**cached, "idempotent_replay": True}

    session_id, conversation_id, customer_id = _ensure_conversation(
        db, user, session_id, conversation_id, customer_id, request.message
    )

    # 先持久化用户消息
    persist_message(
        conversation_id,
        "user",
        request.message,
        meta={"source": "api"},
        sender_id=getattr(user, "id", None),
    )

    from app.services import run_service

    task_no = run_service.make_run_id()
    run_service.create_run(
        task_no,
        conversation_id=conversation_id,
        user_id=getattr(user, "id", None),
        agent_name="supervisor",
        task_type="chat",
        message=request.message,
        input_data={
            "message": request.message[:2000],
            "session_id": session_id,
            "conversation_id": conversation_id,
            "customer_id": customer_id,
            "role": role,
        },
    )

    try:
        from app.harness.runtime.agent_runner import agent_runner

        # 调用统一的 AgentRunner 执行对话，并记录运行结果
        result = await agent_runner.run(
            request.message,
            session_id=session_id,
            customer_id=customer_id,
            task_no=task_no,
            context={
                "role": role,
                "actor": getattr(user, "id", None),
                "conversation_id": conversation_id,
            },
        )
        if not isinstance(result, dict):
            result = {"answer": str(result), "session_id": session_id}
        run_service.finish_run(task_no, result)
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("对话执行失败，返回降级回复: %s", exc)
        error_text = f"{type(exc).__name__}: {exc}"
        run_service.finish_run(task_no, error=error_text)
        result = _fallback_result(
            session_id, (time.perf_counter() - started) * 1000, error_text
        )
        result["task_no"] = task_no

    result.setdefault("session_id", session_id)
    if conversation_id is not None:
        result["conversation_id"] = conversation_id
    result.setdefault("elapsed_ms", round((time.perf_counter() - started) * 1000, 2))

    # 持久化助手回复
    persist_message(
        conversation_id,
        "assistant",
        result.get("answer"),
        meta={
            "intent": result.get("intent"),
            "plan": result.get("plan"),
            "degraded": result.get("degraded", False),
        },
        tool_calls=result.get("tool_calls") or [],
    )

    # 向事件总线广播消息已创建事件（失败忽略）
    event_manager = _load_event_manager()
    if event_manager is not None:
        try:
            event_manager.publish(
                "message.created",
                {
                    "session_id": session_id,
                    "conversation_id": conversation_id,
                    "intent": result.get("intent"),
                    "answer_length": len(str(result.get("answer") or "")),
                },
                source="chat_service",
                session_id=session_id,
            )
        except Exception:
            pass
    if idem_key:
        idempotency_store.finish(idem_key, idem_user, result)
    return result


# 规范化流式事件为统一的 SSE 事件字典
def _normalize_stream_event(raw: Any) -> dict[str, Any]:
    """把 Supervisor 产出的任意事件规范化为 SSE 事件字典。"""
    if not isinstance(raw, dict):
        return {"type": "message", "data": {"content": str(raw)}, "timestamp": _iso_now()}
    event = dict(raw)
    if not event.get("type"):
        event["type"] = "message"
    if not isinstance(event.get("data"), dict):
        event["data"] = {"content": event.get("data")}
    event.setdefault("timestamp", _iso_now())
    return event


# 流式产出对话事件（SSE 事件源）
async def stream_events(
    request: ChatRequest, user: Any = None, db: Any = None
) -> AsyncIterator[dict[str, Any]]:
    """产出 Supervisor 的流式事件；异常时产出 error 事件后结束。"""
    session_id, conversation_id, customer_id, role = _resolve_chat_scope(
        db, request, user
    )

    from app.services.idempotency import idempotency_store

    # 幂等检查：处理中/已完成时直接产出提示事件与 done 事件
    idem_key = str(request.idempotency_key or "").strip()
    idem_user = getattr(user, "id", None) or "anon"
    if idem_key:
        cached = idempotency_store.begin(idem_key, idem_user)
        if cached is not None:
            if cached.get("status") == "running":
                yield {
                    "type": "error",
                    "data": {"message": "相同请求正在处理中，请稍后重试"},
                    "timestamp": _iso_now(),
                }
                yield {
                    "type": "done",
                    "data": {
                        "answer": "",
                        "session_id": session_id,
                        "task_no": None,
                        "degraded": True,
                    },
                    "timestamp": _iso_now(),
                }
                return
            yield {
                "type": "message",
                "data": {"content": "已返回相同请求的首次结果。"},
                "timestamp": _iso_now(),
            }
            yield {
                "type": "done",
                "data": {**cached, "idempotent_replay": True},
                "timestamp": _iso_now(),
            }
            return

    session_id, conversation_id, customer_id = _ensure_conversation(
        db, user, session_id, conversation_id, customer_id, request.message
    )

    # 先持久化用户消息（来源标记为 stream）
    persist_message(
        conversation_id,
        "user",
        request.message,
        meta={"source": "stream"},
        sender_id=getattr(user, "id", None),
    )

    # 流式过程状态：拼接分片答案、记录 done/error 事件
    answer_parts: list[str] = []
    done_answer: str | None = None
    done_payload: dict[str, Any] | None = None
    done_seen = False
    failed = False

    from app.services import run_service

    task_no = run_service.make_run_id()
    run_service.create_run(
        task_no,
        conversation_id=conversation_id,
        user_id=getattr(user, "id", None),
        agent_name="supervisor",
        task_type="chat",
        message=request.message,
        input_data={
            "message": request.message[:2000],
            "session_id": session_id,
            "conversation_id": conversation_id,
            "customer_id": customer_id,
            "role": role,
            "stream": True,
        },
    )

    try:
        from app.harness.runtime.agent_runner import agent_runner

        # 消费 AgentRunner 的异步事件流，规范化后逐条透传给调用方
        async for raw in agent_runner.stream(
            request.message,
            session_id=session_id,
            customer_id=customer_id,
            task_no=task_no,
            context={
                "role": role,
                "actor": getattr(user, "id", None),
                "conversation_id": conversation_id,
            },
        ):
            event = _normalize_stream_event(raw)
            event_type = event.get("type")
            data = event.get("data") or {}
            # 根据事件类型累计答案/记录结束状态/标记失败
            if event_type == "message":
                answer_parts.append(str(data.get("content") or ""))
            elif event_type == "done":
                done_seen = True
                done_answer = str(data.get("answer") or "")
                # 在 done 事件中补充会话标识，便于前端关联
                if conversation_id is not None:
                    data = {
                        **data,
                        "conversation_id": conversation_id,
                        "session_id": session_id,
                    }
                    event["data"] = data
                done_payload = data
            elif event_type == "error":
                failed = True
            yield event
    except asyncio.CancelledError:
        # 客户端取消/连接中断：结束运行记录并释放幂等锁
        run_service.finish_run(task_no, error="请求已取消")
        if idem_key:
            idempotency_store.release(idem_key, idem_user)
        raise
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("流式对话失败: %s", exc)
        failed = True
        run_service.finish_run(task_no, error=f"{type(exc).__name__}: {exc}")
        if idem_key:
            idempotency_store.release(idem_key, idem_user)
        yield {
            "type": "error",
            "data": {"message": f"对话处理失败: {exc}", "session_id": session_id},
            "timestamp": _iso_now(),
        }
    else:
        # 正常结束：根据是否收到 done/error 事件收尾运行记录与幂等状态
        final_payload = done_payload
        if final_payload is not None:
            run_service.finish_run(
                task_no, final_payload, error="流式执行失败" if failed else None
            )
        elif failed:
            run_service.finish_run(task_no, error="流式执行失败")
        else:
            final_payload = {
                "answer": "".join(answer_parts),
                "session_id": session_id,
            }
            run_service.finish_run(task_no, final_payload)
        if idem_key:
            if failed:
                idempotency_store.release(idem_key, idem_user)
            else:
                idempotency_store.finish(idem_key, idem_user, final_payload or {})

    # 上游未发送 done 且未失败时，由本服务补发 done 事件
    if not done_seen and not failed:
        yield {
            "type": "done",
            "data": {
                "answer": "".join(answer_parts),
                "session_id": session_id,
                "conversation_id": conversation_id,
            },
            "timestamp": _iso_now(),
        }

    # 持久化助手最终回复
    final_answer = done_answer or "".join(answer_parts)
    if final_answer:
        persist_message(
            conversation_id,
            "assistant",
            final_answer,
            meta={"degraded": failed, "session_id": session_id},
        )


__all__ = [
    "database_ready",
    "resolve_session",
    "create_conversation",
    "list_conversations",
    "get_conversation",
    "list_messages",
    "close_conversation",
    "persist_message",
    "complete",
    "stream_events",
    "prevalidate_chat_request",
]
