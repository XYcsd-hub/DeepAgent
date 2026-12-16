"""平台监控与 Harness 只读聚合服务。

职责：为 ``/harness/*``、``/tools``、``/skills``、``/events``、``/monitor/*``
接口提供数据聚合。所有对 Harness/监控单例的访问都做延迟导入 + 异常兜底，
底层组件缺失或依赖不可用时返回降级数据而不是抛错。

核心功能：
1. Harness 只读聚合：汇总运行时、生命周期、工具、权限、记忆、技能、事件与状态快照。
2. 工具与技能：列表查询、详情获取、执行工具以及重新加载技能。
3. 事件服务：事件标准化、数据库查询、事件缓存读取与 SSE 事件流开关。
4. 平台监控：异常汇总、工具执行日志、总览/任务/工具/事件/日志/指标监控。

核心流程：
1. 组件解析与容错（_resolve / _safe / _component）
延迟加载 Harness 单例
按 _HARNESS 中的候选模块路径与属性名依次尝试导入组件，并用 _safe 捕获读取异常，统一返回 available/data/error 结构。

2. Harness 只读聚合（harness_runtime / harness_lifecycle / harness_tools / harness_permissions / harness_memory / harness_skills / harness_events / harness_state / harness_overview）
汇总组件状态
分别读取运行时、生命周期、工具、权限与审批、记忆、技能、事件和状态快照，harness_overview 额外统计 Agent 状态分布与各类关键计数。

3. 工具与技能操作（list_tools / get_tool / execute_tool / list_skills / get_skill / reload_skills）
查询与执行
列表与详情操作直接调用 tool_manager / skill_manager 并做异常兜底；execute_tool 执行指定工具，失败时返回 success=False 的标准结果而不抛异常。

4. 事件服务（normalize_event / list_events_from_db / recent_events / event_stats / open_event_stream / close_event_stream / build_sse_payload）
事件标准化与查询
把字典或 AgentEvent 行规范化为统一事件结构，按条件分页查询 agent_events，读取事件管理器缓存/统计与开关事件流，并生成 SSE 数据帧。

5. 异常与日志统计（exceptions / tool_logs / _dependency_health / _db_snapshot / _run_sync / _health）
采集监控数据
统计近 24 小时失败任务、失败工具与异常事件并探测 PostgreSQL/Redis/Milvus 健康状态判定 severity；分页查询 tool_execution_logs，在线程池中带超时执行数据库快照与健康探测。

6. 平台监控聚合（monitor_overview / monitor_tasks / monitor_tools / monitor_events / monitor_logs / monitor_metrics）
输出监控视图
并发汇总任务与 Agent 统计、依赖健康、调度器快照与工具指标；读取 app.log 尾部日志并支持按级别过滤；指标不可用时返回降级快照。
"""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import func, select

from app.core.config import BACKEND_DIR, settings

# 缩短 PostgreSQL 连接超时，避免监控接口长时间阻塞
os.environ.setdefault("PGCONNECT_TIMEOUT", "2")

logger = logging.getLogger(__name__)

# Harness 各子系统单例的候选模块路径与属性名映射
_HARNESS = {
    "runtime": ("app.harness.runtime", "app.harness.runtime.runtime"),
    "lifecycle": ("app.harness.lifecycle", "app.harness.lifecycle.lifecycle_manager"),
    "tools": ("app.harness.tool_manager", "app.harness.tool_manager.tool_manager"),
    "permissions": (
        "app.harness.permission_manager",
        "app.harness.permission_manager.permission_manager",
    ),
    "approvals": (
        "app.harness.permission_manager.approval_manager",
        "app.harness.permission_manager",
    ),
    "memory": ("app.harness.memory_manager", "app.harness.memory_manager.memory_manager"),
    "skills": ("app.harness.skill_manager", "app.harness.skill_manager.skill_manager"),
    "events": ("app.harness.event_manager", "app.harness.event_manager.event_manager"),
    "state": ("app.harness.state_manager", "app.harness.state_manager.state_manager"),
}


# 按候选模块路径延迟导入 Harness 单例
def _resolve(module_paths: tuple[str, ...], attr: str) -> Any:
    """按候选模块路径延迟导入单例，全部失败时返回 ``None``。"""
    for module_path in module_paths:
        try:
            module = importlib.import_module(module_path)
        except Exception:
            continue
        target = getattr(module, attr, None)
        if target is not None:
            return target
    logger.debug("Harness 组件不可用: %s.%s", module_paths[0], attr)
    return None


# 构造统一的组件返回结构
def _component(name: str, data: Any = None, error: str | None = None) -> dict[str, Any]:
    return {
        "component": name,
        "available": error is None,
        "data": data,
        "error": error,
    }


# 安全调用组件读取函数，异常时返回错误结构
def _safe(component: str, func: Callable[[], Any], default: Any = None) -> dict[str, Any]:
    try:
        return _component(component, func())
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("读取 Harness 组件 %s 失败: %s", component, exc)
        return _component(component, default, f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------------------
# Harness 只读聚合
# ---------------------------------------------------------------------------
# 读取运行时状态与快照
def harness_runtime() -> dict[str, Any]:
    manager = _resolve(_HARNESS["runtime"], "agent_runtime")

    def _read() -> dict[str, Any]:
        if manager is None:
            raise RuntimeError("agent_runtime 尚未注册")
        data: dict[str, Any] = {}
        if hasattr(manager, "status"):
            data["status"] = manager.status()
        if hasattr(manager, "snapshot"):
            data["snapshot"] = manager.snapshot()
        return data

    return _safe("runtime", _read, {})


# 读取生命周期快照与 Agent 列表
def harness_lifecycle() -> dict[str, Any]:
    manager = _resolve(_HARNESS["lifecycle"], "lifecycle_manager")

    def _read() -> dict[str, Any]:
        if manager is None:
            raise RuntimeError("lifecycle_manager 尚未注册")
        data = manager.snapshot() if hasattr(manager, "snapshot") else {}
        agents = manager.list_all() if hasattr(manager, "list_all") else []
        return {"snapshot": data, "agents": agents, "total": len(agents)}

    return _safe("lifecycle", _read, {"snapshot": {}, "agents": [], "total": 0})


# 读取工具列表
def harness_tools(role: str | None = None) -> dict[str, Any]:
    manager = _resolve(_HARNESS["tools"], "tool_manager")

    def _read() -> dict[str, Any]:
        if manager is None:
            raise RuntimeError("tool_manager 尚未注册")
        items = manager.list_tools(role=role) if hasattr(manager, "list_tools") else []
        return {"items": items, "total": len(items)}

    return _safe("tools", _read, {"items": [], "total": 0})


# 读取权限快照与审批列表
def harness_permissions() -> dict[str, Any]:
    manager = _resolve(_HARNESS["permissions"], "permission_manager")
    approvals = _resolve(_HARNESS["approvals"], "approval_manager")

    def _read() -> dict[str, Any]:
        if manager is None:
            raise RuntimeError("permission_manager 尚未注册")
        data: dict[str, Any] = {}
        data["snapshot"] = manager.snapshot() if hasattr(manager, "snapshot") else {}
        if approvals is not None and hasattr(approvals, "list"):
            data["approvals"] = approvals.list()
        return data

    return _safe("permissions", _read, {"snapshot": {}, "approvals": []})


# 读取记忆模块快照与统计
def harness_memory() -> dict[str, Any]:
    manager = _resolve(_HARNESS["memory"], "memory_manager")

    def _read() -> dict[str, Any]:
        if manager is None:
            raise RuntimeError("memory_manager 尚未注册")
        data: dict[str, Any] = {}
        if hasattr(manager, "snapshot"):
            data = manager.snapshot()
        else:
            data = {
                "short_term": [],
                "summary": "",
                "long_term": [],
                "profile": {},
            }
        # 附加统计信息（失败时忽略）
        if hasattr(manager, "stats"):
            try:
                data.setdefault("stats", manager.stats())
            except Exception:  # pragma: no cover - 依赖环境
                pass
        return data

    return _safe("memory", _read, {"short_term": [], "summary": "", "long_term": [], "profile": {}})


# 读取技能列表
def harness_skills() -> dict[str, Any]:
    manager = _resolve(_HARNESS["skills"], "skill_manager")

    def _read() -> dict[str, Any]:
        if manager is None:
            raise RuntimeError("skill_manager 尚未注册")
        items = manager.list_skills() if hasattr(manager, "list_skills") else []
        return {"items": items, "total": len(items)}

    return _safe("skills", _read, {"items": [], "total": 0})


# 读取最近事件与事件统计
def harness_events(limit: int = 50) -> dict[str, Any]:
    manager = _resolve(_HARNESS["events"], "event_manager")

    def _read() -> dict[str, Any]:
        if manager is None:
            raise RuntimeError("event_manager 尚未注册")
        items = manager.recent(limit) if hasattr(manager, "recent") else []
        stats = manager.stats() if hasattr(manager, "stats") else {}
        return {"items": items, "total": len(items), "stats": stats}

    return _safe("events", _read, {"items": [], "total": 0, "stats": {}})


# 读取状态快照与检查点列表
def harness_state() -> dict[str, Any]:
    manager = _resolve(_HARNESS["state"], "state_manager")

    def _read() -> dict[str, Any]:
        if manager is None:
            raise RuntimeError("state_manager 尚未注册")
        data = manager.snapshot() if hasattr(manager, "snapshot") else {}
        checkpoints = (
            manager.list_checkpoints() if hasattr(manager, "list_checkpoints") else []
        )
        return {"snapshot": data, "checkpoints": checkpoints}

    return _safe("state", _read, {"snapshot": {}, "checkpoints": []})


# Harness 总览：聚合各组件数据与关键计数
def harness_overview() -> dict[str, Any]:
    """Harness 总览：汇总各组件可用性与关键计数。"""
    runtime = harness_runtime()
    lifecycle = harness_lifecycle()
    tools = harness_tools()
    permissions = harness_permissions()
    memory = harness_memory()
    skills = harness_skills()
    events = harness_events(limit=20)
    state = harness_state()

    # 统计各生命周期状态的 Agent 数量
    lifecycle_data = lifecycle.get("data") or {}
    lifecycle_agents = lifecycle_data.get("agents") or []
    states: dict[str, int] = {}
    for agent in lifecycle_agents:
        state_name = str(agent.get("state") or "unknown")
        states[state_name] = states.get(state_name, 0) + 1

    permission_data = permissions.get("data") or {}
    snapshot = permission_data.get("snapshot") or {}
    roles = snapshot.get("roles") if isinstance(snapshot, dict) else None

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "runtime": runtime,
        "lifecycle": {
            **lifecycle,
            "total": len(lifecycle_agents),
            "states": states,
        },
        "tools": {**tools, "total": (tools.get("data") or {}).get("total", 0)},
        "permissions": {
            **permissions,
            "roles": len(roles) if isinstance(roles, (dict, list)) else 0,
            "pending_approvals": len(
                [
                    item
                    for item in (permission_data.get("approvals") or [])
                    if str(item.get("status", "")).lower() == "pending"
                ]
            ),
        },
        "memory": memory,
        "skills": {**skills, "total": (skills.get("data") or {}).get("total", 0)},
        "events": {**events, "total": (events.get("data") or {}).get("total", 0)},
        "state": state,
        "counts": {
            "agents": len(lifecycle_agents),
            "tools": (tools.get("data") or {}).get("total", 0),
            "skills": (skills.get("data") or {}).get("total", 0),
            "events": (events.get("data") or {}).get("total", 0),
            "roles": len(roles) if isinstance(roles, (dict, list)) else 0,
            "pending_approvals": len(
                [
                    item
                    for item in (permission_data.get("approvals") or [])
                    if str(item.get("status", "")).lower() == "pending"
                ]
            ),
            "checkpoints": len((state.get("data") or {}).get("checkpoints") or []),
        },
    }


# ---------------------------------------------------------------------------
# 工具与技能
# ---------------------------------------------------------------------------
# 获取工具列表
def list_tools(role: str | None = None) -> list[dict[str, Any]]:
    manager = _resolve(_HARNESS["tools"], "tool_manager")
    if manager is None or not hasattr(manager, "list_tools"):
        return []
    try:
        return list(manager.list_tools(role=role) or [])
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("读取工具列表失败: %s", exc)
        return []


# 按名称获取单个工具定义
def get_tool(name: str) -> dict[str, Any] | None:
    manager = _resolve(_HARNESS["tools"], "tool_manager")
    if manager is None or not hasattr(manager, "get"):
        return None
    try:
        spec = manager.get(name)
        if spec is None:
            return None
        return spec.to_dict() if hasattr(spec, "to_dict") else spec
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("读取工具 %s 失败: %s", name, exc)
        return None


# 执行指定工具
def execute_tool(
    name: str, arguments: dict[str, Any] | None, *, role: str = "admin", actor: str | None = None
) -> dict[str, Any]:
    """执行工具：失败时返回 ``success=False`` 的标准结果而不是抛异常。"""
    manager = _resolve(_HARNESS["tools"], "tool_manager")
    started = datetime.now(timezone.utc)
    # 工具管理器未就绪时返回标准失败结果
    if manager is None or not hasattr(manager, "execute"):
        return {
            "tool": name,
            "success": False,
            "data": None,
            "error": "工具管理器（tool_manager）尚未就绪",
            "duration_ms": 0.0,
        }
    try:
        result = manager.execute(name, arguments or {}, role=role, actor=actor)
        # 非字典结果统一包装为失败
        if not isinstance(result, dict):
            return {
                "tool": name,
                "success": False,
                "data": result,
                "error": "工具返回了非标准结果",
                "duration_ms": 0.0,
            }
        result.setdefault("tool", name)
        result.setdefault("success", False)
        result.setdefault("duration_ms", 0.0)
        return result
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("执行工具 %s 失败: %s", name, exc)
        elapsed = (datetime.now(timezone.utc) - started).total_seconds() * 1000
        return {
            "tool": name,
            "success": False,
            "data": None,
            "error": f"{type(exc).__name__}: {exc}",
            "duration_ms": round(elapsed, 2),
        }


# 获取技能列表
def list_skills() -> list[dict[str, Any]]:
    manager = _resolve(_HARNESS["skills"], "skill_manager")
    if manager is None or not hasattr(manager, "list_skills"):
        return []
    try:
        return list(manager.list_skills() or [])
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("读取技能列表失败: %s", exc)
        return []


# 按名称获取技能详情
def get_skill(name: str) -> dict[str, Any] | None:
    manager = _resolve(_HARNESS["skills"], "skill_manager")
    if manager is None:
        return None
    try:
        # 兼容 get_skill 与 get 两种接口
        if hasattr(manager, "get_skill"):
            return manager.get_skill(name)
        spec = manager.get(name) if hasattr(manager, "get") else None
        return spec.to_dict() if hasattr(spec, "to_dict") else spec
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("读取技能 %s 失败: %s", name, exc)
        return None


# 重新加载技能列表
def reload_skills() -> list[dict[str, Any]]:
    manager = _resolve(_HARNESS["skills"], "skill_manager")
    if manager is None or not hasattr(manager, "reload"):
        return []
    try:
        return list(manager.reload() or [])
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("重新加载技能失败: %s", exc)
        return []


# ---------------------------------------------------------------------------
# 事件
# ---------------------------------------------------------------------------
# 获取事件管理器单例
def event_manager_singleton() -> Any:
    return _resolve(_HARNESS["events"], "event_manager")


# 把字典或 ORM 事件行标准化为统一事件字典
def normalize_event(row: Any) -> dict[str, Any]:
    """把 EventDict 或 ORM AgentEvent 行转换成统一事件字典。"""
    # 已经是字典时补齐标准字段
    if isinstance(row, dict):
        payload = dict(row)
        payload.setdefault("type", payload.get("event_type") or "system.event")
        payload.setdefault("payload", {})
        payload.setdefault("timestamp", payload.get("created_at") or "")
        return payload
    # ORM 事件行转换为统一结构
    event_data = getattr(row, "event_data", None) or {}
    return {
        "id": getattr(row, "id", None),
        "type": getattr(row, "event_type", "system.event"),
        "source": event_data.get("source", "system"),
        "correlation_id": getattr(row, "run_id", None),
        "session_id": event_data.get("session_id"),
        "timestamp": str(getattr(row, "created_at", "") or ""),
        "payload": event_data,
    }


# 从 agent_events 表分页查询事件
def list_events_from_db(
    db: Any,
    *,
    page: int = 1,
    page_size: int = 20,
    event_type: str | None = None,
    correlation_id: str | None = None,
    session_id: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """从 agent_events 表查询事件（失败返回空）。"""
    from app.database.postgres.models import AgentEvent

    try:
        conditions = []
        if event_type:
            conditions.append(AgentEvent.event_type == event_type)
        if correlation_id:
            conditions.append(AgentEvent.run_id == correlation_id)
        # session_id 存放在 event_data JSONB 字段中
        if session_id:
            conditions.append(
                AgentEvent.event_data["session_id"].as_string() == session_id
            )
        stmt = select(AgentEvent)
        count_stmt = select(func.count()).select_from(AgentEvent)
        for condition in conditions:
            stmt = stmt.where(condition)
            count_stmt = count_stmt.where(condition)
        total = db.execute(count_stmt).scalar_one()
        stmt = (
            stmt.order_by(AgentEvent.id.desc())
            .offset((max(page, 1) - 1) * page_size)
            .limit(page_size)
        )
        rows = db.execute(stmt).scalars().all()
        return [normalize_event(row) for row in rows], int(total)
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("查询 agent_events 失败，使用事件总线缓存: %s", exc)
        return [], 0


# 读取事件管理器中的最近事件缓存
def recent_events(limit: int = 50, correlation_id: str | None = None) -> list[dict[str, Any]]:
    manager = event_manager_singleton()
    if manager is None:
        return []
    try:
        # 优先使用 history，其次使用 recent
        if hasattr(manager, "history"):
            return list(manager.history(limit=limit, correlation_id=correlation_id) or [])
        if hasattr(manager, "recent"):
            return list(manager.recent(limit) or [])
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("读取事件缓存失败: %s", exc)
    return []


# 获取事件统计
def event_stats() -> dict[str, Any]:
    manager = event_manager_singleton()
    if manager is not None and hasattr(manager, "stats"):
        try:
            return manager.stats()
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("读取事件统计失败: %s", exc)
    return {"total": 0, "by_type": {}}


# 打开事件推送流
def open_event_stream(correlation_id: str | None = None) -> Any:
    manager = event_manager_singleton()
    if manager is None or not hasattr(manager, "open_stream"):
        return None
    try:
        return manager.open_stream(correlation_id)
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("打开事件流失败: %s", exc)
        return None


# 关闭事件推送流
def close_event_stream(queue: Any) -> None:
    manager = event_manager_singleton()
    if manager is None or not hasattr(manager, "close_stream"):
        return
    try:
        manager.close_stream(queue)
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("关闭事件流失败: %s", exc)


# ---------------------------------------------------------------------------
# 监控
# ---------------------------------------------------------------------------
# 同步探测 PostgreSQL / Redis / Milvus 依赖健康状态
def _dependency_health() -> list[dict[str, Any]]:
    """同步探测核心依赖健康状态。"""
    probes: list[tuple[str, Callable[[], Any]]] = []

    # 各依赖的探测函数（延迟导入）
    def _postgres() -> Any:
        from app.database.postgres.connection import check_database

        return check_database()

    def _redis() -> Any:
        from app.database.redis.connection import redis_health

        return redis_health()

    def _milvus() -> Any:
        from app.database.milvus.connection import milvus_health

        return milvus_health()

    probes = [
        ("postgres", _postgres),
        ("redis", _redis),
        ("milvus", _milvus),
    ]
    results: list[dict[str, Any]] = []
    for name, func in probes:
        try:
            value = func()
            # 兼容 (healthy, detail) 元组与布尔值两种返回格式
            if isinstance(value, tuple):
                healthy = bool(value[0])
                detail = str(value[1]) if len(value) > 1 else ""
            else:
                healthy = bool(value)
                detail = "ok" if healthy else "unavailable"
        except Exception as exc:  # pragma: no cover - 依赖环境
            healthy, detail = False, f"{type(exc).__name__}: {exc}"
        results.append(
            {"name": name, "healthy": healthy, "detail": detail[:300]}
        )
    return results


# 汇总近 24 小时的异常监控信息
def exceptions() -> dict[str, Any]:
    """异常监控汇总：失败任务、失败工具、异常事件与依赖健康。"""
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    items: list[dict[str, Any]] = []
    failed_runs = 0
    failed_tools = 0
    try:
        from app.database.postgres.connection import session_scope
        from app.database.postgres.models import (
            AgentEvent,
            AgentRun,
            ToolExecutionLog,
        )

        with session_scope() as session:
            # 查询最近 20 条失败任务记录及总数
            run_rows = (
                session.execute(
                    select(AgentRun)
                    .where(AgentRun.status == "failed", AgentRun.created_at >= since)
                    .order_by(AgentRun.id.desc())
                    .limit(20)
                )
                .scalars()
                .all()
            )
            failed_runs = int(
                session.execute(
                    select(func.count())
                    .select_from(AgentRun)
                    .where(AgentRun.status == "failed", AgentRun.created_at >= since)
                ).scalar_one()
            )
            for row in run_rows:
                items.append(
                    {
                        "type": "agent_run",
                        "id": row.id,
                        "title": f"任务执行失败 {row.run_id}",
                        "error": row.error_message,
                        "time": str(row.finished_at or row.created_at or ""),
                        "run_id": row.run_id,
                    }
                )
            # 查询最近 20 条失败工具执行记录及总数
            tool_rows = (
                session.execute(
                    select(ToolExecutionLog)
                    .where(
                        ToolExecutionLog.status == "failed",
                        ToolExecutionLog.started_at >= since,
                    )
                    .order_by(ToolExecutionLog.id.desc())
                    .limit(20)
                )
                .scalars()
                .all()
            )
            failed_tools = int(
                session.execute(
                    select(func.count())
                    .select_from(ToolExecutionLog)
                    .where(
                        ToolExecutionLog.status == "failed",
                        ToolExecutionLog.started_at >= since,
                    )
                ).scalar_one()
            )
            for row in tool_rows:
                items.append(
                    {
                        "type": "tool_execution",
                        "id": row.id,
                        "title": f"工具执行失败 {row.tool_name}",
                        "error": row.error_message,
                        "time": str(row.finished_at or row.started_at or ""),
                        "run_id": row.run_id,
                    }
                )
            # 查询任务失败或系统事件
            event_rows = (
                session.execute(
                    select(AgentEvent)
                    .where(
                        AgentEvent.event_type.in_(["task.failed", "system.event"]),
                        AgentEvent.created_at >= since,
                    )
                    .order_by(AgentEvent.id.desc())
                    .limit(20)
                )
                .scalars()
                .all()
            )
            for row in event_rows:
                payload = row.event_data or {}
                items.append(
                    {
                        "type": "event",
                        "id": row.id,
                        "title": row.event_type,
                        "error": payload.get("error") or payload.get("message"),
                        "time": str(row.created_at or ""),
                        "run_id": row.run_id,
                    }
                )
    except Exception as exc:  # pragma: no cover - 数据库不可用
        logger.warning("读取异常监控数据失败: %s", exc)

    dependencies = _dependency_health()
    unhealthy = [item for item in dependencies if not item["healthy"]]
    # 根据依赖健康与失败数量判定严重等级
    if unhealthy or failed_runs > 5 or failed_tools > 20:
        severity = "critical"
    elif failed_runs or failed_tools or items:
        severity = "warning"
    else:
        severity = "ok"

    summary = {
        "failed_runs": failed_runs,
        "failed_tools": failed_tools,
        "abnormal_events": len([item for item in items if item["type"] == "event"]),
        "unhealthy_dependencies": len(unhealthy),
    }
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "severity": severity,
        "summary": summary,
        "dependencies": dependencies,
        "items": items[:50],
    }
    # 把本次异常汇总作为系统事件发布出去（失败不影响返回）
    try:
        manager = event_manager_singleton()
        if manager is not None:
            manager.publish(
                "system.event",
                {
                    "source": "exception_monitor",
                    "severity": severity,
                    "summary": summary,
                },
                source="monitor_service",
                persist=False,
            )
    except Exception:  # pragma: no cover - 事件不可用
        pass
    return result


# 分页查询工具执行日志
def tool_logs(
    run_id: str | None = None,
    tool_name: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """分页查询工具执行日志（tool_execution_logs）。"""
    # 规范化分页参数，单页最多 200 条
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 20), 200))
    try:
        from app.database.postgres.connection import session_scope
        from app.database.postgres.models import ToolExecutionLog

        with session_scope() as session:
            conditions = []
            if run_id:
                conditions.append(ToolExecutionLog.run_id == str(run_id))
            if tool_name:
                conditions.append(ToolExecutionLog.tool_name == str(tool_name))
            if status:
                conditions.append(ToolExecutionLog.status == str(status))
            stmt = select(ToolExecutionLog)
            count_stmt = select(func.count()).select_from(ToolExecutionLog)
            for condition in conditions:
                stmt = stmt.where(condition)
                count_stmt = count_stmt.where(condition)
            total = int(session.execute(count_stmt).scalar_one())
            rows = (
                session.execute(
                    stmt.order_by(ToolExecutionLog.id.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
                .scalars()
                .all()
            )
            items = [
                {
                    "id": row.id,
                    "run_id": row.run_id,
                    "tool_name": row.tool_name,
                    "tool_type": row.tool_type,
                    "input_params": row.input_params,
                    "output_result": row.output_result,
                    "status": row.status,
                    "error_message": row.error_message,
                    "duration_ms": row.duration_ms,
                    "started_at": str(row.started_at or ""),
                    "finished_at": str(row.finished_at or ""),
                }
                for row in rows
            ]
    except Exception as exc:  # pragma: no cover - 数据库不可用
        logger.warning("查询工具执行日志失败: %s", exc)
        items, total = [], 0
    pages = (total + page_size - 1) // page_size
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


# 读取任务与 Agent 配置统计快照
def _db_snapshot() -> dict[str, Any]:
    """一次性读取 agent_runs / Agent 配置统计（供线程池调用）。"""
    from app.database.postgres.connection import session_scope
    from app.database.postgres.models import AgentRun
    from app.services import agent_service

    # 聚合任务状态分布与最近 5 条任务
    with session_scope() as session:
        task_rows = session.execute(
            select(AgentRun.status, func.count()).group_by(AgentRun.status)
        ).all()
        task_total = session.execute(
            select(func.count()).select_from(AgentRun)
        ).scalar_one()
        recent = session.execute(
            select(AgentRun).order_by(AgentRun.id.desc()).limit(5)
        ).scalars().all()
        recent_tasks = []
        for item in recent:
            input_data = item.input_data or {}
            output_data = item.output_data or {}
            recent_tasks.append(
                {
                    "id": item.id,
                    "task_no": item.run_id,
                    "status": item.status,
                    "task_type": item.task_type,
                    "title": input_data.get("title"),
                    "agent_id": input_data.get("agent_id"),
                    "progress": output_data.get("progress", 0),
                    "created_at": str(item.created_at or ""),
                }
            )
    # 统计 Agent 配置总数与启用数量
    agent_items, agent_total = agent_service.list_agents(
        None, page=1, page_size=1000
    )
    enabled = len([item for item in agent_items if item.is_enabled])
    return {
        "tasks": {"total": int(task_total), "by_status": {k: int(v) for k, v in task_rows}},
        "agents": {"total": int(agent_total), "enabled": enabled},
        "recent_tasks": recent_tasks,
    }


# 查询最近任务列表（可按状态过滤）
def _task_list(status: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    from app.database.postgres.connection import session_scope
    from app.database.postgres.models import AgentRun

    with session_scope() as session:
        stmt = select(AgentRun).order_by(AgentRun.id.desc()).limit(max(limit, 1))
        if status:
            stmt = stmt.where(AgentRun.status == status)
        rows = session.execute(stmt).scalars().all()
        items = []
        for item in rows:
            input_data = item.input_data or {}
            output_data = item.output_data or {}
            items.append(
                {
                    "id": item.id,
                    "task_no": item.run_id,
                    "status": item.status,
                    "task_type": item.task_type,
                    "title": input_data.get("title"),
                    "progress": output_data.get("progress", 0),
                    "agent_id": input_data.get("agent_id"),
                    "created_at": str(item.created_at or ""),
                    "started_at": str(item.started_at or ""),
                    "finished_at": str(item.finished_at or ""),
                }
            )
        return items


# 在线程池中执行同步函数，带超时与异常兜底
async def _run_sync(
    func: Callable[..., Any], *args: Any, timeout: float = 3.0, default: Any = None
) -> Any:
    """在线程池中执行同步阻塞函数，并加超时保护。"""
    try:
        return await asyncio.wait_for(asyncio.to_thread(func, *args), timeout)
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("监控查询超时或失败（%s）: %s", getattr(func, "__name__", func), exc)
        return default


# 异步并发探测所有依赖的异步健康检查
async def _health() -> list[dict[str, Any]]:
    # 单个依赖的异步探测（带超时）
    async def probe(name: str, func: Callable[[], Any], timeout: float = 2.5) -> dict[str, Any]:
        try:
            result = await asyncio.wait_for(asyncio.to_thread(func), timeout)
            if isinstance(result, tuple):
                healthy = bool(result[0])
                detail = str(result[1]) if len(result) > 1 else ""
            else:
                healthy = bool(result)
                detail = "ok" if healthy else "unavailable"
        except Exception as exc:
            healthy, detail = False, f"{type(exc).__name__}: {exc}"
        return {"name": name, "healthy": healthy, "detail": detail[:300]}

    # 各依赖的探测函数
    def _postgres() -> Any:
        from app.database.postgres.connection import check_database

        return check_database()

    def _redis() -> Any:
        from app.database.redis.connection import redis_health

        return redis_health()

    def _milvus() -> Any:
        from app.database.milvus.connection import milvus_health

        return milvus_health()

    probes = [probe("postgres", _postgres), probe("redis", _redis), probe("milvus", _milvus)]
    return list(await asyncio.gather(*probes))


# 平台总览监控（异步版本）
async def monitor_overview() -> dict[str, Any]:
    snapshot_task = asyncio.create_task(_run_sync(_db_snapshot, timeout=3.0, default={}))
    components = await _health()
    snapshot = await snapshot_task
    tasks = (snapshot or {}).get("tasks") or {"total": 0, "by_status": {}}
    agents = (snapshot or {}).get("agents") or {"total": 0, "enabled": 0}
    recent_tasks = (snapshot or {}).get("recent_tasks") or []
    tools = list_tools()
    scheduler = _component("scheduler")
    # 优先读取调度器快照，其次回退到运行时快照
    runtime_manager = _resolve(_HARNESS["runtime"], "task_scheduler") or _resolve(
        _HARNESS["runtime"], "agent_runtime"
    )
    if runtime_manager is not None and hasattr(runtime_manager, "snapshot"):
        try:
            scheduler = _component("scheduler", runtime_manager.snapshot())
        except Exception as exc:
            scheduler = _component("scheduler", None, str(exc))

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tasks": tasks,
        "agents": agents,
        "tools": {"total": len(tools)},
        "events": event_stats(),
        "scheduler": scheduler,
        "dependencies": components,
        "healthy": all(item["healthy"] for item in components),
        "recent_tasks": recent_tasks,
    }


# 任务监控（异步版本）
async def monitor_tasks(status: str | None = None, limit: int = 20) -> dict[str, Any]:
    snapshot_task = asyncio.create_task(_run_sync(_db_snapshot, timeout=3.0, default={}))
    items_task = asyncio.create_task(
        _run_sync(_task_list, status, limit, timeout=3.0, default=[])
    )
    snapshot, items = await asyncio.gather(snapshot_task, items_task)
    tasks = (snapshot or {}).get("tasks") or {"total": 0, "by_status": {}}
    scheduler: dict[str, Any] = {}
    task_scheduler = _resolve(_HARNESS["runtime"], "task_scheduler")
    if task_scheduler is not None and hasattr(task_scheduler, "snapshot"):
        try:
            scheduler = task_scheduler.snapshot()
        except Exception as exc:
            logger.warning("读取任务调度器快照失败: %s", exc)
    return {"stats": tasks, "scheduler": scheduler, "items": items or []}


# 工具监控：列表与指标
def monitor_tools() -> dict[str, Any]:
    tools = list_tools()
    metrics_data: dict[str, Any] = {}
    metrics = _resolve(("app.monitor.metrics", "app.monitor"), "metrics")
    if metrics is not None and hasattr(metrics, "snapshot"):
        try:
            metrics_data = metrics.snapshot()
        except Exception as exc:
            logger.warning("读取工具指标失败: %s", exc)
    return {
        "total": len(tools),
        "items": tools,
        "metrics": metrics_data.get("tools") if isinstance(metrics_data, dict) else None,
    }


# 事件监控：按类型过滤最近事件
def monitor_events(event_type: str | None = None, limit: int = 50) -> dict[str, Any]:
    items = recent_events(limit=limit)
    if event_type:
        items = [item for item in items if item.get("type") == event_type]
    return {
        "total": len(items),
        "items": items,
        "stats": event_stats(),
    }


# 读取文件末尾若干行（按块读取大文件尾部）
def _tail_lines(path: Path, limit: int, block_size: int = 512 * 1024) -> list[str]:
    if not path.exists():
        return []
    try:
        with path.open("rb") as handle:
            # 定位到文件末尾前 block_size 字节处
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(size - block_size, 0))
            data = handle.read().decode("utf-8", errors="ignore")
        return data.splitlines()[-max(limit, 1) :]
    except OSError as exc:  # pragma: no cover - 文件系统
        logger.warning("读取日志文件失败: %s", exc)
        return []


# 日志监控：读取 app.log 并可选按级别过滤
def monitor_logs(level: str | None = None, limit: int = 200) -> dict[str, Any]:
    log_dir = Path(settings.log_dir)
    if not log_dir.is_absolute():
        log_dir = BACKEND_DIR / log_dir
    log_path = log_dir / "app.log"
    lines = _tail_lines(log_path, limit)
    if level:
        target = level.upper()
        lines = [line for line in lines if target in line.upper()]
    return {
        "path": str(log_path),
        "level": level,
        "total": len(lines),
        "lines": lines,
    }


# 性能指标监控
def monitor_metrics() -> dict[str, Any]:
    metrics = _resolve(("app.monitor.metrics", "app.monitor"), "metrics")
    if metrics is not None and hasattr(metrics, "snapshot"):
        try:
            data = metrics.snapshot()
            if isinstance(data, dict):
                return data
        except Exception as exc:
            logger.warning("读取性能指标失败: %s", exc)
    # 降级：给出基础统计
    snapshot: dict[str, Any] = {}
    try:
        from app.harness.event_manager import event_manager

        snapshot["events"] = event_manager.stats()
    except Exception:
        snapshot["events"] = {"total": 0, "by_type": {}}
    snapshot["tools_total"] = len(list_tools())
    snapshot["degraded"] = True
    return snapshot


# 把事件格式化为 SSE 数据帧
def build_sse_payload(event: dict[str, Any]) -> str:
    """格式化事件为 SSE 数据帧。"""
    normalized = normalize_event(event)
    normalized.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
    return json.dumps(normalized, ensure_ascii=False, default=str)


__all__ = [
    "harness_overview",
    "harness_runtime",
    "harness_lifecycle",
    "harness_tools",
    "harness_permissions",
    "harness_memory",
    "harness_skills",
    "harness_events",
    "harness_state",
    "list_tools",
    "get_tool",
    "execute_tool",
    "list_skills",
    "get_skill",
    "reload_skills",
    "event_manager_singleton",
    "normalize_event",
    "list_events_from_db",
    "recent_events",
    "event_stats",
    "open_event_stream",
    "close_event_stream",
    "monitor_overview",
    "monitor_tasks",
    "monitor_tools",
    "monitor_events",
    "monitor_logs",
    "monitor_metrics",
    "build_sse_payload",
]
