"""Agent 状态统一管理。

维护进程内各 Agent 的状态字典，并基于检查点支持状态快照与恢复：
1. 状态生命周期：create 创建初始状态，get/update 读写状态，变更记录追加到 history。
2. 状态更新规则：保留字段（agent_id/status 等）直接更新，其余字段落入 data，
   其中传入 data 字典时进行合并更新。
3. 检查点操作：save_checkpoint 保存当前状态，restore 从检查点恢复状态。
4. 查询与统计：列举状态、列举检查点，并生成状态总量快照。

核心流程：
1. 创建与读取状态（create / get）
管理 Agent 初始状态
create() 在锁内按 agent_id 创建初始状态并返回深拷贝，已存在时直接返回现有副本；get() 返回指定状态的深拷贝或 None。

2. 更新状态（update）
合并字段并记录历史
状态不存在时自动创建，保留字段直接写顶层（data 字典按合并更新），其它字段写入 data，同时刷新 updated_at 并保留最近 50 条变更历史。

3. 保存检查点（save_checkpoint）
为当前状态生成快照
在锁内获取或创建状态后深拷贝，并调用 checkpoint_manager.save 写入检查点。

4. 恢复状态（restore）
从检查点还原状态
按检查点 ID 获取记录，深拷贝其状态、更新时间并追加恢复历史，再写回进程内状态表。

5. 列表与统计（list_checkpoints / list_states / snapshot / clear）
输出状态汇总信息
list_checkpoints() 返回检查点摘要，list_states() 返回全部状态副本，snapshot() 汇总状态列表、数量与检查点数量，clear() 清空全部状态。
"""

from __future__ import annotations

import copy
import threading
from typing import Any

from app.harness.state_manager.checkpoint_manager import checkpoint_manager
from app.harness.state_manager.state_schema import new_state, now_iso

# 状态结构中的保留字段：更新时直接写顶层，其余字段统一放入 data
_RESERVED = {"agent_id", "session_id", "status", "step", "data", "created_at", "updated_at", "history"}


# Agent 状态管理器（线程安全，进程内单例）
class StateManager:
    # 初始化状态管理器内部锁与状态表
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._states: dict[str, dict[str, Any]] = {}

    # 创建 Agent 初始状态；已存在时返回现有状态副本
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

    # 按 Agent ID 获取状态副本
    def get(self, agent_id: str) -> dict[str, Any] | None:
        with self._lock:
            state = self._states.get(agent_id)
            return copy.deepcopy(state) if state else None

    # 更新状态字段；状态不存在时自动创建，并记录最近 50 条变更历史
    def update(self, agent_id: str, **fields: Any) -> dict[str, Any]:
        with self._lock:
            state = self._states.get(agent_id)
            if state is None:
                state = new_state(agent_id)
                self._states[agent_id] = state
            for key, value in fields.items():
                # 保留字段直接写到顶层，data 为字典时按合并方式更新
                if key in _RESERVED:
                    if key == "data" and isinstance(value, dict):
                        state["data"].update(value)
                    else:
                        state[key] = value
                # 业务自定义字段统一收纳到 data 中
                else:
                    state["data"][key] = value
            state["updated_at"] = now_iso()
            state["history"].append({"at": state["updated_at"], "changes": list(fields)})
            # 仅保留最近 50 条历史，避免记录无限增长
            state["history"] = state["history"][-50:]
            return copy.deepcopy(state)

    # 为指定 Agent 保存当前状态的检查点
    def save_checkpoint(
        self, agent_id: str, label: str | None = None
    ) -> dict[str, Any]:
        with self._lock:
            state = self._states.get(agent_id) or self.create(agent_id)
            checkpoint = checkpoint_manager.save(agent_id, copy.deepcopy(state), label)
        return checkpoint

    # 从检查点恢复状态；检查点不存在时返回 None
    def restore(self, checkpoint_id: str) -> dict[str, Any] | None:
        checkpoint = checkpoint_manager.get(checkpoint_id)
        if not checkpoint:
            return None
        # 深拷贝保存的状态，避免修改检查点内部数据
        state = copy.deepcopy(checkpoint["state"])
        state["updated_at"] = now_iso()
        state.setdefault("history", []).append(
            {"at": state["updated_at"], "changes": [f"restore:{checkpoint_id}"]}
        )
        with self._lock:
            self._states[state["agent_id"]] = state
        return copy.deepcopy(state)

    # 列出检查点摘要信息，可按 Agent ID 过滤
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

    # 列出全部 Agent 状态副本
    def list_states(self) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(state) for state in self._states.values()]

    # 生成状态管理整体快照（状态列表、数量与检查点数量）
    def snapshot(self) -> dict[str, Any]:
        states = self.list_states()
        return {
            "count": len(states),
            "states": states,
            "checkpoints": len(self.list_checkpoints()),
        }

    # 清空全部状态（测试隔离用）
    def clear(self) -> None:
        with self._lock:
            self._states.clear()


# 全局单例：其它模块直接 ``from app.harness.state_manager.state_manager import state_manager``
state_manager = StateManager()
