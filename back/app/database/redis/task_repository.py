"""任务协调存储：运行中任务的状态、并发槽位与取消标记。"""

from __future__ import annotations

import time
from typing import Any

from app.database.redis.cache_repository import cache_repository
from app.database.redis.keys import agent_task


class TaskRepository:
    def _key(self, task_no: str) -> str:
        return agent_task(task_no)

    def save_state(self, task_no: str, state: dict[str, Any], ttl: int = 3600) -> None:
        state = {**state, "updated_at": time.time()}
        cache_repository.set_json(self._key(task_no), state, ttl=ttl)

    def get_state(self, task_no: str) -> dict[str, Any] | None:
        return cache_repository.get_json(self._key(task_no))

    def mark_cancelled(self, task_no: str) -> None:
        state = self.get_state(task_no) or {}
        state["cancelled"] = True
        self.save_state(task_no, state)

    def is_cancelled(self, task_no: str) -> bool:
        state = self.get_state(task_no) or {}
        return bool(state.get("cancelled"))

    def clear(self, task_no: str) -> None:
        cache_repository.delete(self._key(task_no))


task_repository = TaskRepository()
