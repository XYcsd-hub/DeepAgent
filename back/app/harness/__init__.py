"""Harness 核心层入口：导出常用单例，保持轻量。

职责说明：
统一收口智能体运行所需的核心基础设施单例，供 API 层、Agent 层与业务服务直接导入使用。
实现了三个核心功能：
1. 统一导出：集中暴露事件总线、事件管理、工具管理、权限管理、记忆管理等全局单例。
2. 惰性加载：生命周期 / 状态 / 技能三个管理器按需惰性导入（PEP 562），
   避免 Harness 内部模块之间的循环导入。
3. 轻量导入：导入本包不触发业务工具加载、不访问数据库/Redis/Milvus、不做网络请求。

设计约束：

* 导入本包不触发业务工具加载、不访问数据库/Redis/Milvus、不做网络请求；
* 生命周期 / 状态 / 技能三个管理器按需惰性导入（PEP 562），
  避免 Harness 内部模块之间的循环导入。

典型用法::

    from app.harness import event_manager, tool_manager, memory_manager
    from app.harness import lifecycle_manager, state_manager, skill_manager

核心流程：
1. 单例聚合导入
加载全局单例
导入事件总线、事件管理、工具管理、权限审批、记忆管理与运行时调度等全局单例，供上层直接复用。

2. 惰性导出声明（_LAZY_EXPORTS）
登记按需加载目标
记录生命周期、状态、技能三个管理器对应的模块路径与属性名，避免循环导入。

3. 惰性属性访问（__getattr__）
按需加载并缓存
首次访问惰性导出属性时，通过 importlib 导入目标模块、读取单例并写回 globals 缓存。

4. 公共接口声明（__all__）
统一导出符号
声明本包对外暴露的全部单例与管理器名称，约束导入边界。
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


# 惰性属性访问：首次访问时导入对应模块并缓存到模块全局变量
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
