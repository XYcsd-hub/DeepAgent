"""Agent 状态管理子系统。

统一对外暴露状态管理、检查点管理与检查点持久化能力：
1. StateManager：维护各 Agent 的当前状态（创建、读取、更新、恢复快照）。
2. CheckpointManager：负责检查点的保存、查询、列表与容量裁剪。
3. StateRepository：检查点的 JSON 文件持久化（失败时仅保留内存）。

其它模块可直接从本包导入对应的管理器单例或类。

核心流程：
1. 导出状态管理（StateManager / state_manager）
提供 Agent 状态操作入口
从 state_manager 模块导入状态管理器类与全局单例，用于创建、读取、更新与恢复 Agent 状态。

2. 导出检查点管理（CheckpointManager / checkpoint_manager）
提供检查点操作入口
从 checkpoint_manager 模块导入检查点管理器类与全局单例，用于保存、查询与裁剪检查点。

3. 导出状态仓库（StateRepository）
提供检查点持久化实现
从 state_repository 模块导入检查点 JSON 仓库类，供检查点管理器默认使用。

4. 声明公开符号（__all__）
限定包对外导出内容
通过 __all__ 列出公开导出的管理器类、全局单例与仓库类名称。
"""

from app.harness.state_manager.checkpoint_manager import (
    CheckpointManager,
    checkpoint_manager,
)
from app.harness.state_manager.state_manager import StateManager, state_manager
from app.harness.state_manager.state_repository import StateRepository

__all__ = [
    "StateManager",
    "state_manager",
    "CheckpointManager",
    "checkpoint_manager",
    "StateRepository",
]
