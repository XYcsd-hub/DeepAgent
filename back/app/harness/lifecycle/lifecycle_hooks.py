"""生命周期钩子：状态变化时触发回调。

职责说明：
提供按生命周期状态注册回调函数的能力，在注册或状态流转到对应状态时通知外部逻辑。
核心功能：
1. 钩子注册：按状态名称登记回调函数，支持同一状态注册多个钩子。
2. 钩子触发：状态变化时依次执行命中钩子，单个钩子异常只记录日志，不影响主流程。
3. 状态查看：提供已注册钩子数量查询与清空能力。

核心流程：
1. 钩子注册（LifecycleHooks.on）
登记状态回调
把状态名统一转为小写，将回调函数追加到对应状态的钩子列表中。

2. 钩子触发（LifecycleHooks.emit）
安全执行回调
按状态名取出钩子列表的副本逐个调用并传入状态记录字典，单个钩子抛出异常时仅记录 warning 日志，不影响其它钩子与主流程。

3. 钩子查看（LifecycleHooks.list_hooks）
统计已注册钩子
返回各状态名称及其已注册回调数量的字典。

4. 钩子清理（LifecycleHooks.clear）
重置钩子存储
清空 defaultdict 中所有状态的钩子列表，供测试隔离使用。
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Callable

logger = logging.getLogger(__name__)

# 生命周期钩子回调类型：接收状态记录字典，无返回值
Hook = Callable[[dict[str, Any]], None]


# 生命周期钩子管理器：按状态注册并触发回调
class LifecycleHooks:
    """按状态注册钩子；钩子异常只记录日志，不影响主流程。"""

    # 初始化钩子存储（状态名 -> 回调列表）
    def __init__(self) -> None:
        self._hooks: dict[str, list[Hook]] = defaultdict(list)

    # 为指定状态注册一个钩子回调（状态名统一转小写）
    def on(self, state: str, hook: Hook) -> None:
        self._hooks[state.lower()].append(hook)

    # 触发指定状态的全部钩子（逐个隔离异常）
    def emit(self, state: str, record: dict[str, Any]) -> None:
        for hook in list(self._hooks.get(state.lower(), [])):
            try:
                hook(record)
            except Exception as exc:  # pragma: no cover - 用户钩子
                logger.warning("生命周期钩子执行失败 state=%s: %s", state, exc)

    # 清空全部钩子
    def clear(self) -> None:
        self._hooks.clear()

    # 返回各状态已注册的钩子数量
    def list_hooks(self) -> dict[str, int]:
        return {state: len(hooks) for state, hooks in self._hooks.items()}


# 全局单例：生命周期钩子管理器
lifecycle_hooks = LifecycleHooks()
