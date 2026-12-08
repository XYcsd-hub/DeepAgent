"""工具注册表：工具元数据的注册、注销、查询与按角色过滤。"""

from __future__ import annotations

import logging
import threading
from typing import Any

from app.harness.tool_manager.tool_schema import ToolSpec

logger = logging.getLogger(__name__)


class ToolRegistry:
    """进程内工具注册表（线程安全）。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._specs: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        """注册（或覆盖）一个工具。"""
        if not isinstance(spec, ToolSpec):
            raise TypeError("register 仅接受 ToolSpec 实例")
        name = (spec.name or "").strip()
        if not name:
            raise ValueError("工具名称不能为空")
        spec.name = name
        with self._lock:
            if name in self._specs:
                logger.info("工具重复注册，已覆盖: %s", name)
            self._specs[name] = spec

    def unregister(self, name: str) -> None:
        """注销工具（不存在时静默）。"""
        with self._lock:
            self._specs.pop(str(name), None)

    def get(self, name: str) -> ToolSpec | None:
        """按名称获取工具。"""
        with self._lock:
            return self._specs.get(str(name))

    def list(self, role: str | None = None) -> list[ToolSpec]:
        """列出工具；传入角色时按访问策略过滤。"""
        with self._lock:
            specs = [self._specs[key] for key in sorted(self._specs)]
        if role:
            specs = [spec for spec in specs if self._allowed(role, spec)]
        return specs

    def names(self) -> list[str]:
        """全部工具名称（按字母排序）。"""
        with self._lock:
            return sorted(self._specs)

    def count(self) -> int:
        """工具数量。"""
        with self._lock:
            return len(self._specs)

    def clear(self) -> None:
        """清空注册表（测试隔离用）。"""
        with self._lock:
            self._specs.clear()

    def snapshot(self) -> dict[str, Any]:
        """注册表状态快照。"""
        with self._lock:
            specs = list(self._specs.values())
        by_risk: dict[str, int] = {}
        for spec in specs:
            by_risk[spec.risk_level] = by_risk.get(spec.risk_level, 0) + 1
        return {
            "total": len(specs),
            "names": sorted(spec.name for spec in specs),
            "by_risk": by_risk,
        }

    @staticmethod
    def _allowed(role: str, spec: ToolSpec) -> bool:
        """判断角色是否可以看见/调用该工具，异常时默认放行只读展示。"""
        try:
            from app.harness.permission_manager.access_policy import is_permitted

            if is_permitted(role, spec.permission):
                return True
            if is_permitted(role, f"tool:{spec.name}"):
                return True
            from app.harness.permission_manager.permission_manager import (
                permission_manager,
            )

            return permission_manager.is_allowed(role, spec.name, "execute")
        except Exception as exc:  # pragma: no cover - 权限模块异常不应隐藏工具
            logger.warning("工具权限过滤失败(%s): %s", spec.name, exc)
            return True


# 全局单例：装饰器与 ToolManager 共用
tool_registry = ToolRegistry()
