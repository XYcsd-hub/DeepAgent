"""Harness 核心层入口：导出常用单例，保持轻量。

设计约束：

* 导入本包不触发业务工具加载、不访问数据库/Redis/Milvus、不做网络请求；
* 生命周期 / 状态 / 技能三个管理器按需惰性导入（PEP 562），
  避免 Harness 内部模块之间的循环导入。

典型用法::

    from app.harness import event_manager, tool_manager, memory_manager
    from app.harness import lifecycle_manager, state_manager, skill_manager
"""

from __future__ import annotations

from typing import Any

from app.harness.event_manager.event_bus import event_bus
from app.harness.event_manager.event_manager import event_manager
from app.harness.memory_manager.memory_manager import memory_manager
from app.harness.permission_manager.approval_manager import approval_manager
from app.harness.permission_manager.permission_manager import permission_manager
from app.harness.runtime.agent_runner import agent_runner
from app.harness.runtime.runtime import agent_runtime
from app.harness.runtime.task_scheduler import task_scheduler
from app.harness.tool_manager.tool_manager import tool_manager
from app.harness.tool_manager.tool_registry import tool_registry

# 惰性导出：模块名 -> (模块路径, 属性名)
_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "lifecycle_manager": (
        "app.harness.lifecycle.lifecycle_manager",
        "lifecycle_manager",
    ),
    "state_manager": ("app.harness.state_manager.state_manager", "state_manager"),
    "skill_manager": ("app.harness.skill_manager.skill_manager", "skill_manager"),
}


def __getattr__(name: str) -> Any:
    """按需导入生命周期 / 状态 / 技能管理器。"""
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    module = importlib.import_module(target[0])
    value = getattr(module, target[1])
    globals()[name] = value
    return value


__all__ = [
    "event_bus",
    "event_manager",
    "tool_registry",
    "tool_manager",
    "permission_manager",
    "approval_manager",
    "memory_manager",
    "lifecycle_manager",
    "state_manager",
    "skill_manager",
    "agent_runtime",
    "agent_runner",
    "task_scheduler",
]
