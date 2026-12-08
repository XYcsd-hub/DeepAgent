"""检查点管理：保存、恢复、列表与容量控制。"""

from __future__ import annotations

import threading
from typing import Any

from app.harness.state_manager.state_repository import StateRepository
from app.harness.state_manager.state_schema import new_checkpoint


class CheckpointManager:
    def __init__(self, repository: StateRepository | None = None) -> None:
        self.repository = repository or StateRepository()
        self._lock = threading.RLock()

    def save(
        self, agent_id: str, state: dict[str, Any], label: str | None = None
    ) -> dict[str, Any]:
        checkpoint = new_checkpoint(agent_id, state, label)
        with self._lock:
            self.repository.save(checkpoint)
            self.repository.prune()
        return checkpoint

    def get(self, checkpoint_id: str) -> dict[str, Any] | None:
        return self.repository.get(checkpoint_id)

    def list(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        return self.repository.list(agent_id)

    def prune(self, max_records: int = 200) -> None:
        self.repository.prune(max_records)


checkpoint_manager = CheckpointManager()
