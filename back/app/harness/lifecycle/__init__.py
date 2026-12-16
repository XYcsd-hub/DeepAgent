"""生命周期管理子系统：状态定义、状态流转校验、状态钩子与统一管理器。

职责说明：
负责管理 Harness 中各 Agent / 运行实例的生命周期状态，确保状态按合法路径流转，
并在状态变化时触发回调钩子与事件发布。

包含以下核心模块：
1. lifecycle_state：生命周期状态枚举、合法流转关系与流转校验函数。
2. lifecycle_hooks：按状态注册钩子并在状态变化时安全触发回调。
3. lifecycle_manager：Agent 生命周期注册、流转、查询与快照管理。

核心流程：
1. 状态定义导入（lifecycle_state）
提供状态与校验能力
从 lifecycle_state 导入 LifecycleState 与 can_transition，供上层进行状态流转判断。

2. 钩子组件导入（lifecycle_hooks）
提供生命周期回调管理
从 lifecycle_hooks 导入 LifecycleHooks 类与全局单例 lifecycle_hooks。

3. 管理器导入与导出（lifecycle_manager）
提供统一管理入口
从 lifecycle_manager 导入 LifecycleManager 类与全局单例 lifecycle_manager，并通过 __all__ 统一导出子包公开接口。
"""

from app.harness.lifecycle.lifecycle_hooks import LifecycleHooks, lifecycle_hooks
from app.harness.lifecycle.lifecycle_manager import LifecycleManager, lifecycle_manager
from app.harness.lifecycle.lifecycle_state import (
    LifecycleState,
    can_transition,
)

__all__ = [
    "LifecycleState",
    "can_transition",
    "LifecycleHooks",
    "lifecycle_hooks",
    "LifecycleManager",
    "lifecycle_manager",
]
