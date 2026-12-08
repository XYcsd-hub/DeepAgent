"""生命周期钩子：状态变化时触发回调。"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Callable

logger = logging.getLogger(__name__)

Hook = Callable[[dict[str, Any]], None]


class LifecycleHooks:
    """按状态注册钩子；钩子异常只记录日志，不影响主流程。"""

    def __init__(self) -> None:
        self._hooks: dict[str, list[Hook]] = defaultdict(list)

    def on(self, state: str, hook: Hook) -> None:
        self._hooks[state.lower()].append(hook)

    def emit(self, state: str, record: dict[str, Any]) -> None:
        for hook in list(self._hooks.get(state.lower(), [])):
            try:
                hook(record)
            except Exception as exc:  # pragma: no cover - 用户钩子
                logger.warning("生命周期钩子执行失败 state=%s: %s", state, exc)

    def clear(self) -> None:
        self._hooks.clear()

    def list_hooks(self) -> dict[str, int]:
        return {state: len(hooks) for state, hooks in self._hooks.items()}


lifecycle_hooks = LifecycleHooks()
