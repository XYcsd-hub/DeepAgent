"""工具调用执行：参数校验、同步/异步函数调用与结果标准化。

执行器只负责“调用”本身，权限校验、审批与事件发布由 ToolManager 统筹；
任何异常都会被转换为标准失败结果，不向上抛出。
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import time
from typing import Any

from app.harness.tool_manager.tool_result import (
    ToolResult,
    error_result,
    success_result,
)
from app.harness.tool_manager.tool_schema import ToolSpec

logger = logging.getLogger(__name__)


def _run_coroutine(coro: Any) -> Any:
    """在同步上下文中执行协程（已有事件循环时改用独立线程）。"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


class ToolExecutor:
    """工具执行器：负责参数校验与实际函数调用。"""

    def execute(
        self,
        spec: ToolSpec,
        arguments: dict[str, Any] | None = None,
        *,
        role: str = "admin",
        actor: str | None = None,
    ) -> dict[str, Any]:
        """执行工具并返回标准结果。"""
        started = time.perf_counter()
        tool_name = getattr(spec, "name", "unknown")
        if spec is None or spec.func is None:
            return error_result(tool_name, "工具未实现或缺少可执行函数")
        arguments = dict(arguments or {})
        try:
            self._validate_required(spec, arguments)
            kwargs = self._filter_arguments(spec, arguments, role=role, actor=actor)
            func = spec.func
            if inspect.iscoroutinefunction(func):
                data = _run_coroutine(func(**kwargs))
            else:
                data = func(**kwargs)
            if isinstance(data, ToolResult):
                # 工具已自行构造标准结果（可携带失败状态与数据），原样透传。
                return data
            duration = (time.perf_counter() - started) * 1000
            return success_result(tool_name, data, duration_ms=duration)
        except TypeError as exc:
            duration = (time.perf_counter() - started) * 1000
            logger.warning("工具参数不匹配(%s): %s", tool_name, exc)
            return error_result(tool_name, f"参数不匹配: {exc}", duration_ms=duration)
        except Exception as exc:  # pragma: no cover - 业务工具异常
            duration = (time.perf_counter() - started) * 1000
            logger.warning("工具执行异常(%s): %s", tool_name, exc)
            return error_result(tool_name, f"工具执行失败: {exc}", duration_ms=duration)

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _validate_required(spec: ToolSpec, arguments: dict[str, Any]) -> None:
        """校验 JSON Schema 中的必填参数。"""
        schema = spec.parameters or {}
        required = schema.get("required") or []
        missing = [
            key
            for key in required
            if key not in arguments or arguments.get(key) is None
        ]
        if missing:
            raise ValueError("缺少必填参数: " + ", ".join(str(item) for item in missing))

    @staticmethod
    def _filter_arguments(
        spec: ToolSpec,
        arguments: dict[str, Any],
        *,
        role: str,
        actor: str | None,
    ) -> dict[str, Any]:
        """按函数签名裁剪参数，避免 LLM 生成的冗余字段导致 TypeError。"""
        func = spec.func
        if func is None:
            return {}
        try:
            signature = inspect.signature(func)
        except (TypeError, ValueError):  # pragma: no cover - 内建函数
            return arguments
        params = signature.parameters
        if any(item.kind == inspect.Parameter.VAR_KEYWORD for item in params.values()):
            return arguments
        allowed = {
            name
            for name, item in params.items()
            if item.kind
            in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
        }
        filtered = {key: value for key, value in arguments.items() if key in allowed}
        dropped = sorted(set(arguments) - set(filtered))
        if dropped:
            logger.debug("工具 %s 忽略多余参数: %s", spec.name, ", ".join(dropped))
        return filtered


# 全局单例
tool_executor = ToolExecutor()
