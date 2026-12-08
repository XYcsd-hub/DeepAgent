"""生命周期管理子系统。"""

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
