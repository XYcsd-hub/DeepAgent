"""Agent 生命周期统一管理。"""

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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LifecycleManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._agents: dict[str, dict[str, Any]] = {}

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
            record["history"] = record["history"][-50:]
            snapshot = dict(record)
            snapshot["history"] = list(record["history"])
        lifecycle_hooks.emit(target.value, snapshot)
        self._publish(snapshot)
        return snapshot

    def get(self, agent_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._agents.get(agent_id)
            return dict(record) if record else None

    def list_all(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(record) for record in self._agents.values()]

    def on(self, state: str, hook: Callable[[dict[str, Any]], None]) -> None:
        lifecycle_hooks.on(state, hook)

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

    def clear(self) -> None:
        with self._lock:
            self._agents.clear()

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


lifecycle_manager = LifecycleManager()
