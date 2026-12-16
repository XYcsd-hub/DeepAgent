"""
任务协调存储模块：运行中任务的状态、并发槽位与取消标记。

基于 CacheRepository 的 JSON 缓存能力实现：
1. 保存/读取任务状态（带过期时间）。
2. 标记与查询任务是否被取消。
3. 清理任务状态数据。

核心流程：
1. 任务状态读写（save_state / get_state / _key）
持久化任务状态
通过 _key 使用 agent_task 生成键名，save_state 补充 updated_at 后以 JSON 写入缓存（默认 TTL 3600 秒），get_state 读取并返回状态字典或 None。

2. 取消标记管理（mark_cancelled / is_cancelled）
控制任务取消流程
mark_cancelled 读取已有状态并写入 cancelled=True 后保存；is_cancelled 读取状态并返回是否已标记取消。

3. 状态清理（clear）
删除任务状态数据
调用 cache_repository.delete 删除指定任务对应的缓存键。
"""

from __future__ import annotations

import time
from typing import Any

from app.database.redis.cache_repository import cache_repository
from app.database.redis.keys import agent_task


# 任务状态仓库
class TaskRepository:
    # ---- 生成任务状态键
    def _key(self, task_no: str) -> str:
        return agent_task(task_no)

    # ---- 保存任务状态
    def save_state(self, task_no: str, state: dict[str, Any], ttl: int = 3600) -> None:
        """保存任务状态并补充更新时间，默认 1 小时后过期。"""
        state = {**state, "updated_at": time.time()}
        cache_repository.set_json(self._key(task_no), state, ttl=ttl)

    # ---- 读取任务状态
    def get_state(self, task_no: str) -> dict[str, Any] | None:
        """读取任务状态，不存在时返回 None。"""
        return cache_repository.get_json(self._key(task_no))

    # ---- 标记任务已取消
    def mark_cancelled(self, task_no: str) -> None:
        """将任务标记为已取消并写回存储。"""
        state = self.get_state(task_no) or {}
        state["cancelled"] = True
        self.save_state(task_no, state)

    # ---- 判断任务是否已取消
    def is_cancelled(self, task_no: str) -> bool:
        """判断任务是否已被标记取消。"""
        state = self.get_state(task_no) or {}
        return bool(state.get("cancelled"))

    # ---- 清理任务状态
    def clear(self, task_no: str) -> None:
        """删除指定任务的状态数据。"""
        cache_repository.delete(self._key(task_no))


# 全局任务状态仓库实例
task_repository = TaskRepository()
