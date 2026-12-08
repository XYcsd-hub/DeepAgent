"""Deep Agent 核心层入口：按需导出主控 Agent（保持轻量导入）。"""

from __future__ import annotations

from typing import Any


def get_supervisor_agent() -> Any:
    """获取主控 Agent 单例（延迟导入，避免循环依赖与启动开销）。"""
    from app.agents.supervisor.supervisor_agent import get_supervisor_agent as _get

    return _get()


__all__ = ["get_supervisor_agent"]
