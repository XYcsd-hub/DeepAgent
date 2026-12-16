"""检查点管理：保存、恢复、列表与容量控制。

负责在状态快照之上生成检查点记录，并通过仓库层完成持久化：
1. 保存检查点：由当前状态生成检查点，写入仓库后自动触发容量裁剪。
2. 查询检查点：按检查点 ID 获取、按 Agent ID 列表。
3. 容量控制：通过 prune 限制最大记录数，避免检查点无限增长。

核心流程：
1. 初始化仓库（CheckpointManager.__init__）
绑定持久化仓库与锁
未传入 repository 时创建默认 StateRepository，并初始化可重入锁保护并发写入。

2. 保存检查点（CheckpointManager.save）
生成记录并触发裁剪
调用 new_checkpoint 由 Agent ID 与状态构造检查点，在锁内写入仓库并执行 prune() 控制容量。

3. 查询检查点（get / list）
读取检查点记录
get() 按检查点 ID 从仓库获取单条记录；list() 可按 Agent ID 过滤并返回列表。

4. 裁剪检查点（CheckpointManager.prune）
限制检查点总量
默认保留最新 200 条记录，委托仓库层按时间裁剪旧检查点。

5. 提供全局管理器（checkpoint_manager）
共享检查点管理单例
模块底部创建 CheckpointManager 全局单例，供状态管理器与其它模块复用。
"""

from __future__ import annotations

import threading
from typing import Any

from app.harness.state_manager.state_repository import StateRepository
from app.harness.state_manager.state_schema import new_checkpoint


# 检查点管理器：负责检查点的保存、查询与容量控制
class CheckpointManager:
    # 初始化检查点管理器（未提供仓库时使用默认的 JSON 仓库）
    def __init__(self, repository: StateRepository | None = None) -> None:
        self.repository = repository or StateRepository()
        self._lock = threading.RLock()

    # 保存检查点：生成记录写入仓库并自动裁剪超出容量的旧记录
    def save(
        self, agent_id: str, state: dict[str, Any], label: str | None = None
    ) -> dict[str, Any]:
        checkpoint = new_checkpoint(agent_id, state, label)
        with self._lock:
            self.repository.save(checkpoint)
            self.repository.prune()
        return checkpoint

    # 按检查点 ID 获取检查点记录
    def get(self, checkpoint_id: str) -> dict[str, Any] | None:
        return self.repository.get(checkpoint_id)

    # 列出检查点，可按 Agent ID 过滤
    def list(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        return self.repository.list(agent_id)

    # 裁剪检查点，仅保留最新的最大记录数
    def prune(self, max_records: int = 200) -> None:
        self.repository.prune(max_records)


# 全局单例：其它模块共享同一份检查点管理器
checkpoint_manager = CheckpointManager()
