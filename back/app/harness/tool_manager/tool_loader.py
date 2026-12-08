"""工具加载：导入 ``app.tools`` 触发业务工具的装饰器注册。

本模块不直接 import 任何具体工具模块，只负责“加载入口”：
先导入 ``app.tools`` 包（其 ``__init__`` 应导入全部工具子模块），
再兜底遍历子包逐个导入，任何单个工具导入失败只记录 warning。
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
import threading
from typing import Any

from app.harness.tool_manager.tool_registry import tool_registry

logger = logging.getLogger(__name__)


class ToolLoader:
    """业务工具加载器（幂等，可强制重新加载）。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._loaded = False
        self._loading = False
        self._last_error: str | None = None

    def load_all(self, force: bool = False) -> int:
        """加载全部业务工具，返回当前注册表工具数量。"""
        with self._lock:
            if self._loading:
                return tool_registry.count()
            if self._loaded and not force:
                return tool_registry.count()
            self._loading = True
            before = tool_registry.count()
        try:
            import app.tools  # noqa: F401  导入包即触发子模块注册

            self._import_submodules(app.tools)
        except Exception as exc:  # pragma: no cover - 依赖业务代码
            self._last_error = str(exc)
            logger.warning("业务工具加载失败（不影响 Harness 其它能力）: %s", exc)
        finally:
            with self._lock:
                self._loading = False
                self._loaded = True
        after = tool_registry.count()
        if after != before:
            logger.info("业务工具加载完成：新增 %s 个，共 %s 个", after - before, after)
        elif after == 0:
            logger.info("暂未发现业务工具（app.tools 尚未实现工具模块）")
        return after

    def _import_submodules(self, package: Any) -> None:
        """兜底遍历并导入 ``app.tools`` 下的全部子模块。"""
        path = getattr(package, "__path__", None)
        if not path:
            return
        for module in pkgutil.walk_packages(path, prefix=f"{package.__name__}."):
            if module.ispkg:
                continue
            try:
                importlib.import_module(module.name)
            except Exception as exc:  # pragma: no cover - 单个工具异常隔离
                logger.warning("工具模块导入失败(%s): %s", module.name, exc)

    def ensure_loaded(self) -> int:
        """确保工具已加载（首次调用时执行加载）。"""
        return self.load_all()

    def load_module(self, module_name: str) -> int:
        """加载单个工具模块（调试用）。"""
        try:
            importlib.import_module(module_name)
        except Exception as exc:
            self._last_error = str(exc)
            logger.warning("工具模块导入失败(%s): %s", module_name, exc)
        return tool_registry.count()

    def status(self) -> dict[str, Any]:
        """加载状态快照。"""
        with self._lock:
            return {
                "loaded": self._loaded,
                "count": tool_registry.count(),
                "last_error": self._last_error,
            }


# 全局单例
tool_loader = ToolLoader()


def load_tools(force: bool = False) -> int:
    """模块级加载入口：``load_tools()``。"""
    return tool_loader.load_all(force=force)


def ensure_tools_loaded() -> int:
    """确保工具已加载，供 ToolManager 内部调用。"""
    return tool_loader.ensure_loaded()
