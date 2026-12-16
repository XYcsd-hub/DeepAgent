"""工具注册表：工具元数据的注册、注销、查询与按角色过滤。

进程内维护工具名到 ToolSpec 的映射，供装饰器注册与 ToolManager 查询：
1. register / unregister：注册（重名覆盖）与注销工具，并校验名称。
2. get / list / names / count：按名称或角色查询工具及数量。
3. snapshot：统计工具总数、名称列表与风险等级分布。
4. _allowed：按角色判断工具是否可见/可调用，权限模块异常时默认放行。

核心流程：
1. 注册与注销（register / unregister）
维护工具映射表
register() 校验实例类型与工具名非空后写入 _specs（同名覆盖并记录日志），unregister() 按名称移除工具，不存在时静默。

2. 查询工具（get / list / names / count）
读取已注册工具
在锁内按名称获取工具、按名称排序列出工具（传入角色时调用 _allowed 过滤）、返回名称列表与工具数量。

3. 生成快照（snapshot）
统计注册表状态
汇总工具总数、按名称排序的工具名列表以及按 risk_level 分组的风险等级分布。

4. 角色权限过滤（ToolRegistry._allowed）
判断工具可见性
依次通过 access_policy.is_permitted 检查工具权限标识与 tool:{name}，再查询 permission_manager.is_allowed 的 execute 权限，异常时默认返回 True。
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from app.harness.tool_manager.tool_schema import ToolSpec

logger = logging.getLogger(__name__)


# 进程内工具注册表：线程安全地保存工具元数据
class ToolRegistry:
    """进程内工具注册表（线程安全）。"""

    # 初始化注册表内部锁与工具映射表
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._specs: dict[str, ToolSpec] = {}

    # 注册（或覆盖）一个工具，校验类型与名称非空
    def register(self, spec: ToolSpec) -> None:
        """注册（或覆盖）一个工具。"""
        if not isinstance(spec, ToolSpec):
            raise TypeError("register 仅接受 ToolSpec 实例")
        name = (spec.name or "").strip()
        if not name:
            raise ValueError("工具名称不能为空")
        spec.name = name
        with self._lock:
            # 同名工具已存在时记录日志并直接覆盖
            if name in self._specs:
                logger.info("工具重复注册，已覆盖: %s", name)
            self._specs[name] = spec

    # 注销工具（不存在时静默忽略）
    def unregister(self, name: str) -> None:
        """注销工具（不存在时静默）。"""
        with self._lock:
            self._specs.pop(str(name), None)

    # 按名称获取工具定义
    def get(self, name: str) -> ToolSpec | None:
        """按名称获取工具。"""
        with self._lock:
            return self._specs.get(str(name))

    # 列出工具（按名称排序），传入角色时按访问策略过滤
    def list(self, role: str | None = None) -> list[ToolSpec]:
        """列出工具；传入角色时按访问策略过滤。"""
        with self._lock:
            specs = [self._specs[key] for key in sorted(self._specs)]
        if role:
            specs = [spec for spec in specs if self._allowed(role, spec)]
        return specs

    # 返回全部工具名称（按字母排序）
    def names(self) -> list[str]:
        """全部工具名称（按字母排序）。"""
        with self._lock:
            return sorted(self._specs)

    # 返回已注册工具数量
    def count(self) -> int:
        """工具数量。"""
        with self._lock:
            return len(self._specs)

    # 清空注册表（测试隔离用）
    def clear(self) -> None:
        """清空注册表（测试隔离用）。"""
        with self._lock:
            self._specs.clear()

    # 生成注册表状态快照（总数、名称列表与风险等级分布）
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

    # 判断角色是否可以看见/调用该工具，异常时默认放行只读展示
    @staticmethod
    def _allowed(role: str, spec: ToolSpec) -> bool:
        """判断角色是否可以看见/调用该工具，异常时默认放行只读展示。"""
        try:
            from app.harness.permission_manager.access_policy import is_permitted

            # 依次检查权限标识与工具级权限
            if is_permitted(role, spec.permission):
                return True
            if is_permitted(role, f"tool:{spec.name}"):
                return True
            # 兜底查询权限管理器的通用 execute 权限
            from app.harness.permission_manager.permission_manager import (
                permission_manager,
            )

            return permission_manager.is_allowed(role, spec.name, "execute")
        except Exception as exc:  # pragma: no cover - 权限模块异常不应隐藏工具
            logger.warning("工具权限过滤失败(%s): %s", spec.name, exc)
            return True


# 全局单例：装饰器与 ToolManager 共用
tool_registry = ToolRegistry()
