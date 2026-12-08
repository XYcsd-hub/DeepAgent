"""Agent 状态统一管理。"""

from __future__ import annotations

import copy
import threading
from typing import Any

from app.harness.state_manager.checkpoint_manager import checkpoint_manager
from app.harness.state_manager.state_schema import new_state, now_iso

_RESERVED = {"agent_id", "session_id", "status", "step", "data", "created_at", "updated_at", "history"}


class StateManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._states: dict[str, dict[str, Any]] = {}

    def create(
        self,
        agent_id: str,
        session_id: str | None = None,
        initial: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if agent_id in self._states:
                return copy.deepcopy(self._states[agent_id])
            state = new_state(agent_id, session_id, initial)
            self._states[agent_id] = state
            return copy.deepcopy(state)

    def get(self, agent_id: str) -> dict[str, Any] | None:
        with self._lock:
            state = self._states.get(agent_id)
            return copy.deepcopy(state) if state else None

    def update(self, agent_id: str, **fields: Any) -> dict[str, Any]:
        with self._lock:
            state = self._states.get(agent_id)
            if state is None:
                state = new_state(agent_id)
                self._states[agent_id] = state
            for key, value in fields.items():
                if key in _RESERVED:
                    if key == "data" and isinstance(value, dict):
                        state["data"].update(value)
                    else:
                        state[key] = value
                else:
                    state["data"][key] = value
            state["updated_at"] = now_iso()
            state["history"].append({"at": state["updated_at"], "changes": list(fields)})
            state["history"] = state["history"][-50:]
            return copy.deepcopy(state)

    def save_checkpoint(
        self, agent_id: str, label: str | None = None
    ) -> dict[str, Any]:
        with self._lock:
            state = self._states.get(agent_id) or self.create(agent_id)
            checkpoint = checkpoint_manager.save(agent_id, copy.deepcopy(state), label)
        return checkpoint

    def restore(self, checkpoint_id: str) -> dict[str, Any] | None:
        checkpoint = checkpoint_manager.get(checkpoint_id)
        if not checkpoint:
            return None
        state = copy.deepcopy(checkpoint["state"])
        state["updated_at"] = now_iso()
        state.setdefault("history", []).append(
            {"at": state["updated_at"], "changes": [f"restore:{checkpoint_id}"]}
        )
        with self._lock:
            self._states[state["agent_id"]] = state
        return copy.deepcopy(state)

    def list_checkpoints(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        records = checkpoint_manager.list(agent_id)
        return [
            {
                "checkpoint_id": item["checkpoint_id"],
                "agent_id": item["agent_id"],
                "label": item.get("label"),
                "created_at": item.get("created_at"),
            }
            for item in records
        ]

    def list_states(self) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(state) for state in self._states.values()]

    def snapshot(self) -> dict[str, Any]:
        states = self.list_states()
        return {
            "count": len(states),
            "states": states,
            "checkpoints": len(self.list_checkpoints()),
        }

    def clear(self) -> None:
        with self._lock:
            self._states.clear()


state_manager = StateManager()
