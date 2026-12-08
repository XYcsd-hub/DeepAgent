"""Agent 任务服务：基于 agent_runs / agent_events。

24 表中没有 tasks / events 表，因此：
- 任务主记录写入 agent_runs（task_no 即 run_id）；
- 进度、标题、agent_id 等附加信息放在 input_data / output_data（JSONB）；
- 事件查询读取 agent_events（run_id 关联 agent_runs.run_id）。
数据库不可用时保留进程内任务存储作为降级。
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from itertools import count
from typing import Any

from sqlalchemy import func, select, text

from app.core.constants import Roles, TaskStatus
from app.core.exceptions import BusinessError, NotFoundError
from app.database.postgres.connection import session_scope
from app.database.postgres.models import AgentEvent, AgentRun
from app.database.redis.task_repository import task_repository
from app.schemas.task import TaskCreate, TaskOut

logger = logging.getLogger(__name__)

_DB_CHECK_TTL = 15.0
_db_state: bool | None = None
_db_checked_at = 0.0

_memory_lock = threading.Lock()
_memory_tasks: dict[int, dict[str, Any]] = {}
_memory_task_seq = count(1)

_background_tasks: set[asyncio.Task] = set()


# ---------------------------------------------------------------------------
# 基础设施探测与工具函数
# ---------------------------------------------------------------------------
def database_ready(force: bool = False) -> bool:
    """带缓存的数据库可用性探测，避免无库时反复等待连接超时。"""
    global _db_state, _db_checked_at
    now = time.monotonic()
    if not force and _db_state is not None and (now - _db_checked_at) < _DB_CHECK_TTL:
        return _db_state
    _db_checked_at = now
    try:
        with session_scope() as session:
            session.execute(text("SELECT 1"))
        _db_state = True
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("数据库不可用，任务数据降级到内存存储: %s", exc)
        _db_state = False
    return _db_state


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _make_task_no() -> str:
    return f"TASK{_utcnow():%Y%m%d%H%M%S}{uuid.uuid4().hex[:8].upper()}"


def _load_supervisor() -> Any:
    try:
        from app.agents.supervisor.supervisor_agent import get_supervisor_agent

        return get_supervisor_agent()
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("SupervisorAgent 尚不可用: %s", exc)
        return None


def _load_task_scheduler() -> Any:
    for module_path in ("app.harness.runtime", "app.harness.runtime.task_scheduler"):
        try:
            module = __import__(module_path, fromlist=["task_scheduler"])
            scheduler = getattr(module, "task_scheduler", None)
            if scheduler is not None:
                return scheduler
        except Exception:
            continue
    return None


def _load_event_manager() -> Any:
    for module_path in ("app.harness.event_manager", "app.harness.event_manager.event_manager"):
        try:
            module = __import__(module_path, fromlist=["event_manager"])
            manager = getattr(module, "event_manager", None)
            if manager is not None:
                return manager
        except Exception:
            continue
    return None


def _publish(event_type: str, payload: dict[str, Any], *, task_no: str | None = None) -> None:
    manager = _load_event_manager()
    if manager is None:
        return
    try:
        manager.publish(
            event_type,
            payload,
            source="task_service",
            correlation_id=task_no,
        )
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.debug("发布任务事件失败: %s", exc)


# ---------------------------------------------------------------------------
# ORM → API 映射
# ---------------------------------------------------------------------------
def _run_out(run: AgentRun) -> TaskOut:
    input_data = dict(run.input_data or {})
    output_data = dict(run.output_data or {})
    return TaskOut(
        id=run.id,
        task_no=run.run_id,
        agent_id=input_data.get("agent_id"),
        conversation_id=run.conversation_id,
        task_type=run.task_type or "chat",
        title=input_data.get("title"),
        input=input_data,
        status=run.status,
        result=output_data,
        error=run.error_message,
        progress=int(output_data.get("progress", 0) or 0),
        started_at=run.started_at,
        finished_at=run.finished_at,
        created_at=run.created_at,
        updated_at=run.finished_at or run.created_at,
    )


def _task_out(task: Any) -> TaskOut:
    if isinstance(task, AgentRun):
        return _run_out(task)
    return TaskOut.model_validate(task)


def _find_run(session: Any, task_no: str) -> AgentRun | None:
    return session.execute(
        select(AgentRun).where(AgentRun.run_id == task_no)
    ).scalar_one_or_none()


def _update_task(task_no: str, **fields: Any) -> None:
    """更新 agent_runs（数据库优先，失败时更新内存任务）。"""
    if database_ready():
        try:
            with session_scope() as session:
                run = _find_run(session, task_no)
                if run is not None:
                    if "status" in fields:
                        run.status = fields["status"]
                    if "error" in fields:
                        run.error_message = fields["error"]
                    if "started_at" in fields:
                        run.started_at = fields["started_at"]
                    if "finished_at" in fields:
                        run.finished_at = fields["finished_at"]
                    output = dict(run.output_data or {})
                    if "result" in fields and isinstance(fields["result"], dict):
                        output.update(fields["result"])
                    if "progress" in fields:
                        output["progress"] = fields["progress"]
                    run.output_data = output
            return
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("更新任务失败（尝试内存）: %s", exc)
    with _memory_lock:
        item = next(
            (row for row in _memory_tasks.values() if row.get("task_no") == task_no),
            None,
        )
        if item is not None:
            item.update(fields)


# ---------------------------------------------------------------------------
# 内存降级
# ---------------------------------------------------------------------------
def _memory_find(task_no: str | int | None = None) -> dict[str, Any] | None:
    with _memory_lock:
        for item in _memory_tasks.values():
            if task_no is None:
                continue
            if isinstance(task_no, int):
                if item["id"] == task_no:
                    return item
            elif item["task_no"] == task_no:
                return item
    return None


def _memory_list(
    *, page: int, page_size: int, status: str | None, agent_id: int | None
) -> tuple[list[dict[str, Any]], int]:
    with _memory_lock:
        items = list(_memory_tasks.values())
    if status:
        items = [item for item in items if item.get("status") == status]
    if agent_id is not None:
        items = [item for item in items if item.get("agent_id") == agent_id]
    items.sort(key=lambda item: item.get("id", 0), reverse=True)
    total = len(items)
    start = (max(page, 1) - 1) * page_size
    return items[start : start + page_size], total


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------
def list_tasks(
    db: Any,
    *,
    page: int = 1,
    page_size: int = 10,
    status: str | None = None,
    agent_id: int | None = None,
    conversation_id: int | None = None,
    task_type: str | None = None,
) -> tuple[list[TaskOut], int]:
    if database_ready():
        try:
            conditions = []
            if status:
                conditions.append(AgentRun.status == status)
            if conversation_id is not None:
                conditions.append(AgentRun.conversation_id == conversation_id)
            if task_type:
                conditions.append(AgentRun.task_type == task_type)
            if agent_id is not None:
                conditions.append(
                    AgentRun.input_data["agent_id"].as_integer() == agent_id
                )
            stmt = select(AgentRun)
            count_stmt = select(func.count()).select_from(AgentRun)
            for condition in conditions:
                stmt = stmt.where(condition)
                count_stmt = count_stmt.where(condition)
            total = db.execute(count_stmt).scalar_one()
            stmt = (
                stmt.order_by(AgentRun.id.desc())
                .offset((max(page, 1) - 1) * page_size)
                .limit(page_size)
            )
            rows = db.execute(stmt).scalars().all()
            return [_run_out(row) for row in rows], int(total)
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("查询任务列表失败，使用内存数据: %s", exc)
    items, total = _memory_list(
        page=page, page_size=page_size, status=status, agent_id=agent_id
    )
    return [_task_out(item) for item in items], total


def get_task(db: Any, task_id: int) -> TaskOut:
    if database_ready():
        try:
            run = db.get(AgentRun, task_id)
            if run is not None:
                return _run_out(run)
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("查询任务详情失败，使用内存数据: %s", exc)
    item = _memory_find(task_id)
    if item is None:
        raise NotFoundError(f"任务不存在: {task_id}")
    return _task_out(item)


def create_task(db: Any, payload: TaskCreate, user: Any = None) -> TaskOut:
    """创建任务（agent_runs）；``auto_run`` 为真且带 message 时后台执行。"""
    task_no = _make_task_no()
    task_input = dict(payload.input or {})
    if payload.message:
        task_input.setdefault("message", payload.message)
    if payload.session_id:
        task_input.setdefault("session_id", payload.session_id)
    if payload.customer_id is not None:
        task_input.setdefault("customer_id", payload.customer_id)
    if payload.agent_name:
        task_input.setdefault("agent_name", payload.agent_name)
    if payload.agent_id is not None:
        task_input["agent_id"] = payload.agent_id
    title = payload.title or (payload.message[:50] if payload.message else None)
    if title:
        task_input["title"] = title

    run = AgentRun(
        run_id=task_no,
        conversation_id=payload.conversation_id,
        user_id=getattr(user, "id", None),
        agent_name=payload.agent_name or "supervisor",
        task_type=payload.task_type or "chat",
        input_data=task_input,
        output_data={"progress": 0},
        status=TaskStatus.PENDING,
    )
    task: TaskOut | None = None
    if database_ready():
        try:
            db.add(run)
            db.commit()
            db.refresh(run)
            task = _run_out(run)
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("创建任务写库失败，使用内存任务: %s", exc)
            try:
                db.rollback()
            except Exception:
                pass

    if task is None:
        now = _utcnow()
        with _memory_lock:
            task_id = next(_memory_task_seq)
            item = {
                "id": task_id,
                "task_no": task_no,
                "agent_id": payload.agent_id,
                "conversation_id": payload.conversation_id,
                "task_type": payload.task_type or "chat",
                "title": title,
                "input": task_input,
                "status": TaskStatus.PENDING,
                "result": {"progress": 0},
                "error": None,
                "progress": 0,
                "started_at": None,
                "finished_at": None,
                "created_at": now,
                "updated_at": now,
            }
            _memory_tasks[task_id] = item
        task = _task_out(item)

    _publish(
        "task.created",
        {"task_no": task.task_no, "task_type": task.task_type, "title": task.title},
        task_no=task.task_no,
    )

    if payload.auto_run and payload.message:
        _schedule_run(
            task_id=task.id,
            task_no=task.task_no,
            message=payload.message,
            session_id=payload.session_id or f"task:{task.task_no}",
            customer_id=payload.customer_id,
            agent_name=payload.agent_name,
            role=getattr(user, "role", None) or Roles.CUSTOMER,
            actor=getattr(user, "id", None),
        )
    return task


def cancel_task(db: Any, task_id: int) -> TaskOut:
    task = get_task(db, task_id)
    if task.status not in (TaskStatus.RUNNING, TaskStatus.PENDING):
        raise BusinessError(f"任务当前状态为 {task.status}，无法取消")

    finished_at = _utcnow()
    if database_ready():
        try:
            run = db.get(AgentRun, task_id)
            if run is not None:
                run.status = TaskStatus.CANCELLED
                run.finished_at = finished_at
                run.error_message = "用户取消"
                db.commit()
                db.refresh(run)
                _mark_cancelled(task.task_no)
                return _run_out(run)
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("取消任务写库失败，使用内存数据: %s", exc)
            try:
                db.rollback()
            except Exception:
                pass

    with _memory_lock:
        item = _memory_tasks.get(task_id)
        if item is None:
            raise NotFoundError(f"任务不存在: {task_id}")
        item["status"] = TaskStatus.CANCELLED
        item["error"] = "用户取消"
        item["finished_at"] = finished_at
        item["updated_at"] = finished_at
    _mark_cancelled(task.task_no)
    return _task_out(item)


def _mark_cancelled(task_no: str) -> None:
    try:
        task_repository.mark_cancelled(task_no)
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.debug("写入任务取消标记失败: %s", exc)
    scheduler = _load_task_scheduler()
    if scheduler is not None and hasattr(scheduler, "cancel"):
        try:
            scheduler.cancel(task_no)
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.debug("调度器取消任务失败: %s", exc)


def task_events(db: Any, task_id: int, limit: int = 100) -> dict[str, Any]:
    task = get_task(db, task_id)
    items: list[dict[str, Any]] = []
    manager = _load_event_manager()
    if manager is not None:
        try:
            if hasattr(manager, "history"):
                items = list(
                    manager.history(limit=limit, correlation_id=task.task_no) or []
                )
            elif hasattr(manager, "recent"):
                items = list(
                    manager.recent(limit=limit, correlation_id=task.task_no) or []
                )
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("读取任务事件失败: %s", exc)

    if not items:
        try:
            from app.harness.event_manager import event_bus

            items = list(event_bus.history(limit=limit, correlation_id=task.task_no) or [])
        except Exception:
            items = []

    if not items:
        try:
            rows = db.execute(
                select(AgentEvent)
                .where(AgentEvent.run_id == task.task_no)
                .order_by(AgentEvent.sequence_no.asc())
                .limit(limit)
            ).scalars().all()
            items = [
                {
                    "id": row.id,
                    "type": row.event_type,
                    "source": (row.event_data or {}).get("source", "system"),
                    "correlation_id": row.run_id,
                    "session_id": (row.event_data or {}).get("session_id"),
                    "timestamp": str(row.created_at or ""),
                    "payload": row.event_data or {},
                }
                for row in rows
            ]
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("查询 agent_events 失败: %s", exc)

    return {"task_no": task.task_no, "total": len(items), "items": items}


# ---------------------------------------------------------------------------
# 统计与后台执行
# ---------------------------------------------------------------------------
def task_stats(db: Any) -> dict[str, Any]:
    if database_ready():
        try:
            rows = db.execute(
                select(AgentRun.status, func.count()).group_by(AgentRun.status)
            ).all()
            total = db.execute(select(func.count()).select_from(AgentRun)).scalar_one()
            by_status = {str(status): int(count) for status, count in rows}
            return {
                "total": int(total),
                "by_status": by_status,
                "running": by_status.get(TaskStatus.RUNNING, 0),
                "pending": by_status.get(TaskStatus.PENDING, 0),
            }
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("统计任务失败，使用内存数据: %s", exc)

    with _memory_lock:
        items = list(_memory_tasks.values())
    by_status: dict[str, int] = {}
    for item in items:
        status = str(item.get("status"))
        by_status[status] = by_status.get(status, 0) + 1
    return {
        "total": len(items),
        "by_status": by_status,
        "running": by_status.get(TaskStatus.RUNNING, 0),
        "pending": by_status.get(TaskStatus.PENDING, 0),
    }


def task_overview(db: Any) -> dict[str, Any]:
    stats = task_stats(db)
    recent, _ = list_tasks(db, page=1, page_size=5)
    scheduler: dict[str, Any] = {}
    harness_scheduler = _load_task_scheduler()
    if harness_scheduler is not None and hasattr(harness_scheduler, "snapshot"):
        try:
            scheduler = harness_scheduler.snapshot()
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("读取调度器快照失败: %s", exc)
    return {
        "stats": stats,
        "recent": [item.model_dump(mode="json") for item in recent],
        "scheduler": scheduler,
    }


def _schedule_run(
    *,
    task_id: int,
    task_no: str,
    message: str,
    session_id: str,
    customer_id: int | None,
    agent_name: str | None,
    role: str,
    actor: int | None,
) -> None:
    coro_factory = lambda: _execute_task(  # noqa: E731
        task_id=task_id,
        task_no=task_no,
        message=message,
        session_id=session_id,
        customer_id=customer_id,
        agent_name=agent_name,
        role=role,
        actor=actor,
    )
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        thread = threading.Thread(
            target=lambda: asyncio.run(coro_factory()), daemon=True
        )
        thread.start()
        return
    job = loop.create_task(coro_factory())
    _background_tasks.add(job)
    job.add_done_callback(_background_tasks.discard)


async def _execute_task(
    *,
    task_id: int,
    task_no: str,
    message: str,
    session_id: str,
    customer_id: int | None,
    agent_name: str | None,
    role: str,
    actor: int | None,
) -> None:
    """后台执行任务：内部自建数据库会话，不跨请求复用 Session。"""
    try:
        if task_repository.is_cancelled(task_no):
            _update_task(task_no, status=TaskStatus.CANCELLED, finished_at=_utcnow())
            return
    except Exception:
        pass

    started = _utcnow()
    _update_task(
        task_no,
        status=TaskStatus.RUNNING,
        started_at=started,
        progress=5,
    )
    try:
        from app.harness.runtime.agent_runner import agent_runner

        # AgentRunner 内部统一走 task_scheduler，并负责事件与生命周期埋点
        result = await agent_runner.run(
            message,
            session_id=session_id,
            customer_id=customer_id,
            task_no=task_no,
            context={"role": role, "actor": actor},
            agent_name=agent_name or "supervisor",
        )

        if not isinstance(result, dict):
            result = {"answer": str(result)}

        try:
            cancelled = task_repository.is_cancelled(task_no)
        except Exception:
            cancelled = False
        if cancelled:
            _update_task(
                task_no,
                status=TaskStatus.CANCELLED,
                result=result,
                error="任务已取消",
                finished_at=_utcnow(),
            )
            return

        _update_task(
            task_no,
            status=TaskStatus.SUCCEEDED,
            result=result,
            progress=100,
            finished_at=_utcnow(),
        )
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("后台任务执行失败 %s: %s", task_no, exc)
        _update_task(
            task_no,
            status=TaskStatus.FAILED,
            error=f"{type(exc).__name__}: {exc}",
            finished_at=_utcnow(),
        )


__all__ = [
    "database_ready",
    "list_tasks",
    "get_task",
    "create_task",
    "cancel_task",
    "task_events",
    "task_stats",
    "task_overview",
]
