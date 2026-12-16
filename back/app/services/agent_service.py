"""Agent 配置与运行管理服务。

24 表中没有 agent_configs，Agent 配置改为**进程内配置注册表**（可由代码/
配置文件初始化），运行记录写入 ``agent_runs``。

核心功能：
1. 配置注册表：内置多个默认专业 Agent，支持通过 Redis 与进程内快照持久化恢复。
2. 配置 CRUD：分页查询、详情获取、创建、更新与删除 Agent 配置。
3. 运行 Agent：调用 AgentRunner 执行消息，并把运行记录与结果写入 agent_runs。
4. 状态与任务：聚合 Agent 的生命周期、运行时与状态信息，以及查询 Agent 任务列表。

核心流程：
1. 注册表初始化（_seed_registry / _load_registry / _persist_registry）
加载默认 Agent 配置
模块加载时从 Redis 或进程内快照恢复配置并补齐默认专业 Agent；变更时序列化注册表并持久化，Redis 失败时保留进程内快照。

2. 配置管理（list_agents / get_agent / create_agent / update_agent / delete_agent）
维护 Agent 配置
在进程内注册表中按类型与启用状态分页查询，校验名称唯一后创建、更新或删除配置并同步持久化。

3. 运行 Agent（run_agent）
执行并记录运行
生成本次 run_id 与会话 ID，先写入 running 状态的 AgentRun，再调用 agent_runner.run 传入工具/技能配置，完成后回写成功/失败状态与结果。

4. 状态与任务查询（agent_status / agent_tasks）
聚合运行信息
读取 lifecycle_manager、agent_runtime 与 state_manager 聚合生命周期、运行时与状态快照，并通过 task_service.list_tasks 查询该 Agent 的任务列表。
"""

from __future__ import annotations

import copy
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from app.core.constants import Roles, TaskStatus
from app.core.exceptions import ConflictError, NotFoundError
from app.database.postgres.connection import session_scope
from app.database.postgres.models import AgentRun
from app.schemas.agent import (
    AgentConfigCreate,
    AgentConfigOut,
    AgentConfigUpdate,
    AgentRunRequest,
)
from app.services import task_service

logger = logging.getLogger(__name__)

# 配置注册表的并发读写锁（可重入锁）
_registry_lock = threading.RLock()
# 进程内 Agent 配置注册表：agent_id -> 配置字典
_registry: dict[int, dict[str, Any]] = {}
# 下一个可用的 Agent 自增 ID
_next_id = 1
# Redis 不可用时的进程内持久化快照（跨 _registry.clear() 保留）
_persisted_snapshot: list[dict[str, Any]] = []
# Redis 中保存配置注册表的键名
_CONFIG_CACHE_KEY = "agent:config:registry"


# 获取当前 UTC 时间
def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# 生成 Agent 运行编号（TASK + 时间戳 + 随机后缀）
def _make_run_id() -> str:
    return f"TASK{_utcnow():%Y%m%d%H%M%S}{uuid.uuid4().hex[:8].upper()}"


# 默认内置的 Agent 配置列表（包含客服主控与各专业子 Agent）
_DEFAULT_AGENTS: list[dict[str, Any]] = [
    {
        "name": "客服主控 Agent",
        "agent_type": "supervisor",
        "description": "理解用户诉求，规划并协调专业子 Agent 完成闭环处理",
        "tools": ["get_order", "get_tracking_info", "check_refund_eligibility", "create_ticket"],
        "skills": ["after_sales_analysis"],
    },
    {
        "name": "订单调查 Agent",
        "agent_type": "order",
        "description": "查询订单、核对商品与金额、处理改单/取消",
        "tools": ["get_order", "modify_order", "cancel_order", "get_customer_info"],
        "skills": ["order_investigation"],
    },
    {
        "name": "支付退款 Agent",
        "agent_type": "payment",
        "description": "支付状态排查、退款资格判断与退款申请",
        "tools": ["get_order", "check_refund_eligibility", "create_refund", "query_refund"],
        "skills": ["refund_processing"],
    },
    {
        "name": "物流调查 Agent",
        "agent_type": "logistics",
        "description": "物流轨迹跟踪、异常识别与催件",
        "tools": ["get_tracking_info", "report_logistics_issue"],
        "skills": ["logistics_investigation"],
    },
    {
        "name": "投诉工单 Agent",
        "agent_type": "ticket",
        "description": "投诉分析、工单创建/分配/闭环",
        "tools": [
            "analyze_complaint", "generate_solution", "create_ticket",
            "assign_ticket", "update_ticket", "close_ticket",
        ],
        "skills": ["complaint_handling"],
    },
    {
        "name": "知识检索 Agent",
        "agent_type": "knowledge",
        "description": "客服政策、FAQ 与售后规则检索",
        "tools": ["search_customer_policy", "search_faq"],
        "skills": ["after_sales_analysis"],
    },
    {
        "name": "客户会员 Agent",
        "agent_type": "account",
        "description": "客户资料、会员等级与历史行为分析",
        "tools": ["get_customer_info", "get_membership", "update_customer_info"],
        "skills": ["after_sales_analysis"],
    },
]


# 把注册表序列化为可 JSON 写入的列表
def _serialize_registry() -> list[dict[str, Any]]:
    """把注册表转换为可 JSON 序列化的列表。"""
    with _registry_lock:
        items = []
        for item in _registry.values():
            value = dict(item)
            # 时间字段转为 ISO 字符串，便于 JSON 序列化
            for key in ("created_at", "updated_at"):
                if isinstance(value.get(key), datetime):
                    value[key] = value[key].isoformat()
            items.append(value)
    return items


# 持久化 Agent 配置注册表
def _persist_registry() -> None:
    """持久化 Agent 配置：Redis 优先，进程内快照兜底。"""
    global _persisted_snapshot
    snapshot = _serialize_registry()
    # 先保存进程内快照，保证 Redis 不可用时数据不丢失
    _persisted_snapshot = copy.deepcopy(snapshot)
    try:
        from app.database.redis.connection import get_redis

        client = get_redis()
        if client is not None:
            client.set(_CONFIG_CACHE_KEY, json.dumps(snapshot, ensure_ascii=False))
    except Exception as exc:  # pragma: no cover - Redis 不可用
        logger.warning("持久化 Agent 配置失败（使用进程内快照）: %s", exc)


# 从 Redis 或进程内快照恢复 Agent 配置注册表
def _load_registry() -> bool:
    """从 Redis 或进程内快照恢复注册表；返回是否加载到数据。"""
    global _next_id, _persisted_snapshot
    raw = None
    try:
        # 优先从 Redis 读取配置快照
        from app.database.redis.connection import get_redis

        client = get_redis()
        if client is not None:
            raw = client.get(_CONFIG_CACHE_KEY)
    except Exception as exc:  # pragma: no cover - Redis 不可用
        logger.warning("读取 Agent 配置失败: %s", exc)
    payload: Any = None
    if raw:
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            payload = None
    # Redis 无有效数据时回退到进程内快照
    if not isinstance(payload, list) or not payload:
        payload = copy.deepcopy(_persisted_snapshot)
    if not isinstance(payload, list) or not payload:
        return False
    loaded: dict[int, dict[str, Any]] = {}
    # 过滤非法条目并按 id 重建注册表字典
    for item in payload:
        if not isinstance(item, dict) or item.get("id") is None:
            continue
        loaded[int(item["id"])] = dict(item)
    if not loaded:
        return False
    with _registry_lock:
        # 加锁替换内存注册表，并修正下一个自增 ID
        _registry.clear()
        _registry.update(loaded)
        _next_id = max(loaded) + 1
        if not _persisted_snapshot:
            _persisted_snapshot = copy.deepcopy(list(loaded.values()))
    return True


# 初始化 Agent 注册表：恢复持久化数据并补齐默认 Agent
def _seed_registry() -> None:
    global _next_id
    with _registry_lock:
        loaded = _load_registry()
        if _registry:
            # 已持久化时补齐缺失的默认 Agent
            existing_types = {
                str(item.get("agent_type")) for item in _registry.values()
            }
            now = _utcnow()
            added = False
            for item in _DEFAULT_AGENTS:
                if item["agent_type"] in existing_types:
                    continue
                agent_id = _next_id
                _next_id += 1
                _registry[agent_id] = {
                    "id": agent_id,
                    "name": item["name"],
                    "agent_type": item["agent_type"],
                    "description": item.get("description"),
                    "model": None,
                    "system_prompt": None,
                    "tools": list(item.get("tools") or []),
                    "skills": list(item.get("skills") or []),
                    "config": {"temperature": 0.3, "max_steps": 6},
                    "is_enabled": True,
                    "created_at": now,
                    "updated_at": now,
                }
                added = True
            if added or loaded:
                _persist_registry()
            return
        # 注册表为空时写入全部默认 Agent
        now = _utcnow()
        for item in _DEFAULT_AGENTS:
            agent_id = _next_id
            _next_id += 1
            _registry[agent_id] = {
                "id": agent_id,
                "name": item["name"],
                "agent_type": item["agent_type"],
                "description": item.get("description"),
                "model": None,
                "system_prompt": None,
                "tools": list(item.get("tools") or []),
                "skills": list(item.get("skills") or []),
                "config": {"temperature": 0.3, "max_steps": 6},
                "is_enabled": True,
                "created_at": now,
                "updated_at": now,
            }
        _persist_registry()


# 模块加载时初始化默认 Agent 注册表
_seed_registry()


# 把注册表字典转换为输出模型
def _to_out(item: dict[str, Any]) -> AgentConfigOut:
    return AgentConfigOut(**item)


# 延迟加载 SupervisorAgent
def _load_supervisor() -> Any:
    try:
        from app.agents.supervisor.supervisor_agent import get_supervisor_agent

        return get_supervisor_agent()
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("SupervisorAgent 尚不可用: %s", exc)
        return None


# ---------------------------------------------------------------------------
# 配置 CRUD（进程内）
# ---------------------------------------------------------------------------
# 分页查询 Agent 配置列表
def list_agents(
    db: Any,
    *,
    page: int = 1,
    page_size: int = 10,
    agent_type: str | None = None,
    is_enabled: bool | None = None,
) -> tuple[list[AgentConfigOut], int]:
    with _registry_lock:
        items = [dict(item) for item in _registry.values()]
    # 按类型与启用状态过滤
    if agent_type:
        items = [item for item in items if item.get("agent_type") == agent_type]
    if is_enabled is not None:
        items = [item for item in items if bool(item.get("is_enabled")) is bool(is_enabled)]
    items.sort(key=lambda item: item.get("id", 0), reverse=True)
    total = len(items)
    start = (max(page, 1) - 1) * page_size
    return [_to_out(item) for item in items[start : start + page_size]], total


# 按 ID 获取单个 Agent 配置
def get_agent(db: Any, agent_id: int) -> AgentConfigOut:
    with _registry_lock:
        item = _registry.get(int(agent_id))
        if item is None:
            raise NotFoundError(f"Agent 不存在: {agent_id}")
        return _to_out(dict(item))


# 创建 Agent 配置
def create_agent(db: Any, payload: AgentConfigCreate) -> AgentConfigOut:
    global _next_id
    now = _utcnow()
    with _registry_lock:
        # 校验 Agent 名称唯一
        if any(item["name"] == payload.name for item in _registry.values()):
            raise ConflictError("Agent 名称已存在")
        # 分配自增 ID 并写入注册表
        item = {
            "id": _next_id,
            **payload.model_dump(),
            "created_at": now,
            "updated_at": now,
        }
        _next_id += 1
        _registry[item["id"]] = item
        result = _to_out(dict(item))
    _persist_registry()
    return result


# 更新 Agent 配置
def update_agent(db: Any, agent_id: int, payload: AgentConfigUpdate) -> AgentConfigOut:
    with _registry_lock:
        item = _registry.get(int(agent_id))
        if item is None:
            raise NotFoundError(f"Agent 不存在: {agent_id}")
        # 仅更新请求中显式传入的字段
        data = payload.model_dump(exclude_unset=True)
        new_name = data.get("name")
        # 改名时检查名称是否与其他 Agent 冲突
        if new_name and any(
            other["name"] == new_name and other["id"] != item["id"]
            for other in _registry.values()
        ):
            raise ConflictError("Agent 名称已存在")
        for key, value in data.items():
            if value is not None:
                item[key] = value
        item["updated_at"] = _utcnow()
        result = _to_out(dict(item))
    _persist_registry()
    return result


# 删除 Agent 配置
def delete_agent(db: Any, agent_id: int) -> dict[str, Any]:
    with _registry_lock:
        if int(agent_id) not in _registry:
            raise NotFoundError(f"Agent 不存在: {agent_id}")
        _registry.pop(int(agent_id), None)
    _persist_registry()
    return {"id": agent_id, "deleted": True}


# ---------------------------------------------------------------------------
# 运行
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# 运行
# ---------------------------------------------------------------------------
# 运行指定 Agent 并记录运行结果
async def run_agent(
    db: Any, agent_id: int, payload: AgentRunRequest, user: Any = None
) -> dict[str, Any]:
    """运行 Agent：调用 SupervisorAgent，运行记录写入 agent_runs。"""
    agent = get_agent(db, agent_id)
    # 生成运行 ID 与会话 ID（未指定会话时自动创建）
    run_id = _make_run_id()
    session_id = payload.session_id or f"agent:{agent.id}:{uuid.uuid4().hex[:12]}"
    started_at = _utcnow()
    run = AgentRun(
        run_id=run_id,
        conversation_id=payload.conversation_id,
        user_id=getattr(user, "id", None),
        agent_name=agent.agent_type or agent.name,
        task_type="agent_run",
        input_data={
            "message": payload.message,
            "session_id": session_id,
            "customer_id": payload.customer_id,
            "agent_id": agent.id,
            "agent_type": agent.agent_type,
            "title": f"Agent 运行: {agent.name}",
        },
        output_data={},
        status=TaskStatus.RUNNING,
        started_at=started_at,
    )
    # 先写入运行记录，失败不阻断后续执行
    try:
        db.add(run)
        db.commit()
        db.refresh(run)
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("创建 AgentRun 失败（继续执行）: %s", exc)
        try:
            db.rollback()
        except Exception:
            pass

    started = time.perf_counter()
    status = TaskStatus.SUCCEEDED
    error: str | None = None
    try:
        from app.harness.runtime.agent_runner import agent_runner

        # 调用 AgentRunner 执行消息；主控负责编排，专业 Agent 按配置过滤工具
        result = await agent_runner.run(
            payload.message,
            session_id=session_id,
            customer_id=payload.customer_id,
            task_no=run_id,
            context={
                "role": getattr(user, "role", None) or Roles.CUSTOMER,
                "actor": getattr(user, "id", None),
                "agent_id": agent.id,
                "agent_config": {
                    "system_prompt": agent.system_prompt,
                    # 主控负责编排，不按子 Agent 的工具清单过滤；
                    # 专业 Agent 则严格使用配置中的工具与技能。
                    "tools": (
                        list(agent.tools or [])
                        if agent.agent_type != "supervisor"
                        else []
                    ),
                    "skills": (
                        list(agent.skills or [])
                        if agent.agent_type != "supervisor"
                        else []
                    ),
                },
            },
            agent_name=agent.agent_type or "supervisor",
        )
        if not isinstance(result, dict):
            result = {"answer": str(result), "session_id": session_id}
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("Agent 运行失败: %s", exc)
        # 执行异常时记录失败状态并返回降级结果
        status = TaskStatus.FAILED
        error = str(exc)
        result = {
            "answer": "抱歉，Agent 核心暂不可用，请稍后再试。",
            "intent": "system_error",
            "plan": [],
            "tool_calls": [],
            "session_id": session_id,
            "task_no": run_id,
            "degraded": True,
            "error": f"{type(exc).__name__}: {exc}",
        }

    # 补充会话、任务号与耗时等通用字段
    result.setdefault("session_id", session_id)
    result.setdefault("task_no", run_id)
    result.setdefault("elapsed_ms", round((time.perf_counter() - started) * 1000, 2))

    # 回写最终状态与结果到 agent_runs
    try:
        with session_scope() as session:
            row = session.execute(
                select(AgentRun).where(AgentRun.run_id == run_id)
            ).scalar_one_or_none()
            if row is not None:
                row.status = status
                row.output_data = result
                row.error_message = error
                row.finished_at = _utcnow()
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("更新 AgentRun 状态失败（已忽略）: %s", exc)

    return {
        "agent_id": agent.id,
        "agent_name": agent.agent_type or agent.name,
        "run_id": run_id,
        "task_no": run_id,
        "task_id": getattr(run, "id", None),
        "result": result,
    }


# ---------------------------------------------------------------------------
# 状态与任务
# ---------------------------------------------------------------------------
# 汇总 Agent 的生命周期、运行时与状态快照
def agent_status(db: Any, agent_id: int) -> dict[str, Any]:
    agent = get_agent(db, agent_id)
    lifecycle = None
    runtime: dict[str, Any] = {}
    state = None

    # 按 id / 名称 / 前缀多种键尝试读取生命周期记录
    try:
        from app.harness.lifecycle import lifecycle_manager

        for key in (str(agent.id), agent.name, f"agent:{agent.id}"):
            record = lifecycle_manager.get(key)
            if record:
                lifecycle = record
                break
    except Exception as exc:  # pragma: no cover
        logger.debug("读取生命周期状态失败: %s", exc)

    # 读取全局运行时状态与快照
    try:
        from app.harness.runtime import agent_runtime

        if hasattr(agent_runtime, "status"):
            runtime["status"] = agent_runtime.status()
        if hasattr(agent_runtime, "snapshot"):
            runtime["snapshot"] = agent_runtime.snapshot()
    except Exception as exc:  # pragma: no cover
        logger.debug("读取运行时状态失败: %s", exc)

    # 读取该 Agent 自身的状态记录
    try:
        from app.harness.state_manager import state_manager

        state = state_manager.get(str(agent.id))
    except Exception as exc:  # pragma: no cover
        logger.debug("读取 Agent 状态失败: %s", exc)

    return {
        "agent_id": agent.id,
        "name": agent.name,
        "enabled": agent.is_enabled,
        "lifecycle": lifecycle,
        "runtime": runtime,
        "state": state,
    }


# 分页查询该 Agent 关联的任务列表
def agent_tasks(
    db: Any, agent_id: int, *, page: int = 1, page_size: int = 10
) -> tuple[list[Any], int]:
    get_agent(db, agent_id)
    return task_service.list_tasks(
        db, page=page, page_size=page_size, agent_id=agent_id
    )


__all__ = [
    "list_agents",
    "get_agent",
    "create_agent",
    "update_agent",
    "delete_agent",
    "run_agent",
    "agent_status",
    "agent_tasks",
]
