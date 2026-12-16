"""工具加载：导入 ``app.tools`` 触发业务工具的装饰器注册。

本模块不直接 import 任何具体工具模块，只负责“加载入口”：
先导入 ``app.tools`` 包（其 ``__init__`` 应导入全部工具子模块），
再兜底遍历子包逐个导入，任何单个工具导入失败只记录 warning。

核心功能：
1. load_all：幂等加载工具，支持 force 强制重载，并防止重复并发加载。
2. _import_submodules：遍历 app.tools 下的子模块并逐个导入，隔离单个模块异常。
3. load_module：按模块名加载单个工具模块（调试用）。
4. status：返回加载状态、当前工具数量与最近一次错误。

核心流程：
1. 加载全部工具（ToolLoader.load_all）
幂等触发业务工具注册
在锁内处理并发与已加载标记，导入 app.tools 包并兜底遍历子模块，失败记录 last_error，最后返回注册表当前工具数量。

2. 兜底导入子模块（ToolLoader._import_submodules）
扫描并导入工具模块
通过 pkgutil.walk_packages 遍历包内非包子模块逐个导入，单个模块导入异常仅记录 warning。

3. 状态查询与单模块加载（ensure_loaded / load_module / status）
提供加载器控制接口
ensure_loaded() 触发 load_all；load_module() 导入指定模块名并返回工具数量；status() 返回 loaded、count 与 last_error 快照。

4. 模块级加载入口（load_tools / ensure_tools_loaded）
封装全局单例调用
load_tools() 透传 force 参数调用 tool_loader.load_all，ensure_tools_loaded() 调用 tool_loader.ensure_loaded 供 ToolManager 内部使用。
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
import threading
from typing import Any

from app.harness.tool_manager.tool_registry import tool_registry

logger = logging.getLogger(__name__)


# 业务工具加载器（幂等，可强制重新加载）
class ToolLoader:
    """业务工具加载器（幂等，可强制重新加载）。"""

    # 初始化加载器内部锁与加载状态标记
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._loaded = False
        self._loading = False
        self._last_error: str | None = None

    # 加载全部业务工具：幂等，force=True 时强制重新扫描
    def load_all(self, force: bool = False) -> int:
        """加载全部业务工具，返回当前注册表工具数量。"""
        with self._lock:
            # 已有加载进行中或已加载且未强制刷新时，直接返回当前数量
            if self._loading:
                return tool_registry.count()
            if self._loaded and not force:
                return tool_registry.count()
            self._loading = True
            before = tool_registry.count()
        try:
            # 导入包本身即触发 app.tools 下的装饰器注册
            import app.tools  # noqa: F401  导入包即触发子模块注册

            # 兜底逐个导入子模块，防止子模块未被 __init__ 显式导入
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

    # 兜底遍历并导入 app.tools 下的全部子模块（单个失败只告警）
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

    # 确保工具已加载（首次调用时执行加载）
    def ensure_loaded(self) -> int:
        """确保工具已加载（首次调用时执行加载）。"""
        return self.load_all()

    # 加载单个工具模块（调试用，失败只记录错误）
    def load_module(self, module_name: str) -> int:
        """加载单个工具模块（调试用）。"""
        try:
            importlib.import_module(module_name)
        except Exception as exc:
            self._last_error = str(exc)
            logger.warning("工具模块导入失败(%s): %s", module_name, exc)
        return tool_registry.count()

    # 返回加载状态快照（是否加载、工具数量与最近错误）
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


# 模块级加载入口：load_tools()
def load_tools(force: bool = False) -> int:
    """模块级加载入口：``load_tools()``。"""
    return tool_loader.load_all(force=force)


# 确保工具已加载（供 ToolManager 内部调用）
def ensure_tools_loaded() -> int:
    """确保工具已加载，供 ToolManager 内部调用。"""
    return tool_loader.ensure_loaded()
