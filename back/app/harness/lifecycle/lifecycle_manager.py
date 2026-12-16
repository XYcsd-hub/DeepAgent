"""Agent 生命周期统一管理。

职责说明：
维护各个 Agent 实例的生命周期状态、最近一次流转详情与历史轨迹，并在状态变更时
触发钩子回调与事件总线事件。

核心功能：
1. 实例注册：为 Agent 创建初始生命周期记录（默认 created 状态）。
2. 状态流转：校验流转合法性后更新状态、追加历史（最多保留 50 条）。
3. 钩子与事件：状态变更后触发生命周期钩子并发布 agent.lifecycle 事件。
4. 查询与快照：支持按实例查询、列出全部实例以及汇总各状态数量。

核心流程：
1. 实例注册（LifecycleManager.register）
创建初始生命周期记录
在锁内检查 agent_id 是否已存在，不存在时通过 normalize_state 规范初始状态，构造包含状态、previous、detail、时间与注册历史的记录并触发对应状态钩子。

2. 状态流转（LifecycleManager.transition）
校验并更新状态
规范目标状态后获取记录（不存在则先注册），调用 can_transition 校验流转合法性，非法时抛出 ValueError，合法时更新状态、detail、时间并追加历史（仅保留最近 50 条）。

3. 回调与事件发布（lifecycle_hooks.emit / LifecycleManager._publish）
通知状态变化
状态更新后先触发目标状态的钩子回调，再通过 event_bus.publish 发布 agent.lifecycle 事件，事件发布异常静默忽略。

4. 查询接口（LifecycleManager.get / list_all / on）
读取记录与注册钩子
get 按 agent_id 返回记录副本，list_all 返回全部实例记录副本，on 将钩子注册请求透传给全局 lifecycle_hooks。

5. 快照与清理（LifecycleManager.snapshot / clear）
汇总状态分布
snapshot 聚合全部实例、总数、各状态计数与钩子数量；clear 在锁内清空全部实例记录，供测试隔离使用。
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any, Callable

from app.harness.lifecycle.lifecycle_hooks import lifecycle_hooks
from app.harness.lifecycle.lifecycle_state import (
    LifecycleState,
    can_transition,
    normalize_state,
)


# 获取当前 UTC 时间的 ISO 字符串
def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Agent 生命周期管理器（线程安全，进程内单例）
class LifecycleManager:
    # 初始化管理器内部锁与实例记录表
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._agents: dict[str, dict[str, Any]] = {}

    # 注册 Agent 实例；已存在时直接返回现有记录
    def register(
        self, agent_id: str, initial: str = LifecycleState.CREATED.value
    ) -> dict[str, Any]:
        with self._lock:
            existing = self._agents.get(agent_id)
            if existing:
                return existing
            state = normalize_state(initial).value
            record = {
                "agent_id": agent_id,
                "state": state,
                "previous": None,
                "detail": None,
                "updated_at": _now(),
                "history": [{"state": state, "at": _now(), "detail": "register"}],
            }
            self._agents[agent_id] = record
            lifecycle_hooks.emit(state, record)
            return dict(record)

    # 执行状态流转：校验合法性并更新记录、历史、钩子与事件
    def transition(
        self, agent_id: str, state: str, detail: str | None = None
    ) -> dict[str, Any]:
        target = normalize_state(state)
        with self._lock:
            record = self._agents.get(agent_id)
            if record is None:
                record = self.register(agent_id)
            current = record["state"]
            if not can_transition(current, target):
                raise ValueError(f"非法生命周期流转: {current} -> {target.value}")
            if current == target.value and record.get("detail") == detail:
                return dict(record)
            record["previous"] = current
            record["state"] = target.value
            record["detail"] = detail
            record["updated_at"] = _now()
            record["history"].append(
                {"state": target.value, "at": _now(), "detail": detail}
            )
            # 仅保留最近 50 条流转历史，避免记录无限增长
            record["history"] = record["history"][-50:]
            snapshot = dict(record)
            snapshot["history"] = list(record["history"])
        lifecycle_hooks.emit(target.value, snapshot)
        self._publish(snapshot)
        return snapshot

    # 按 Agent ID 查询生命周期记录
    def get(self, agent_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._agents.get(agent_id)
            return dict(record) if record else None

    # 列出全部 Agent 生命周期记录
    def list_all(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(record) for record in self._agents.values()]

    # 注册状态钩子（透传 LifecycleHooks）
    def on(self, state: str, hook: Callable[[dict[str, Any]], None]) -> None:
        lifecycle_hooks.on(state, hook)

    # 生成生命周期整体快照（实例明细、总数、各状态计数与钩子数量）
    def snapshot(self) -> dict[str, Any]:
        agents = self.list_all()
        by_state: dict[str, int] = {}
        for agent in agents:
            by_state[agent["state"]] = by_state.get(agent["state"], 0) + 1
        return {
            "agents": agents,
            "count": len(agents),
            "by_state": by_state,
            "hooks": lifecycle_hooks.list_hooks(),
        }

    # 清空全部实例记录（测试隔离用）
    def clear(self) -> None:
        with self._lock:
            self._agents.clear()

    # 向事件总线发布生命周期变更事件（失败静默，不影响主流程）
    @staticmethod
    def _publish(record: dict[str, Any]) -> None:
        try:
            from app.harness.event_manager.event_bus import event_bus

            event_bus.publish(
                "agent.lifecycle",
                {"agent_id": record["agent_id"], "state": record["state"]},
                source="lifecycle",
            )
        except Exception:
            pass


# 全局单例：生命周期管理器
lifecycle_manager = LifecycleManager()
