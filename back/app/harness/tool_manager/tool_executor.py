"""工具调用执行：参数校验、同步/异步函数调用与结果标准化。

执行器只负责“调用”本身，权限校验、审批与事件发布由 ToolManager 统筹；
任何异常都会被转换为标准失败结果，不向上抛出。

核心功能：
1. 参数校验：检查 JSON Schema 中声明的必填参数。
2. 参数裁剪：按函数签名过滤 LLM 生成的冗余字段，避免 TypeError。
3. 函数调用：支持同步函数与异步协程（同步上下文下自动在线程中运行协程）。
4. 结果标准化：将返回值包装为 ToolResult，异常统一转为失败结果。

核心流程：
1. 执行入口（ToolExecutor.execute）
校验并调用工具函数
记录开始时间，检查 spec 与 func 是否有效，随后依次执行必填校验、参数裁剪、同步或异步函数调用，并将返回值包装为标准结果。

2. 必填参数校验（ToolExecutor._validate_required）
检查缺失参数
读取 spec.parameters 中的 required 列表，若参数缺失或值为 None 则抛出 ValueError。

3. 参数裁剪（ToolExecutor._filter_arguments）
过滤冗余字段
根据函数签名保留允许的形参名，支持 **kwargs 时全量保留，被丢弃字段记录 debug 日志。

4. 协程执行（_run_coroutine）
同步上下文运行异步函数
无运行中事件循环时直接 asyncio.run，已有事件循环时在单线程线程池中运行协程以避免冲突。

5. 结果标准化（success_result / error_result / ToolResult）
统一返回结构
工具返回 ToolResult 时原样透传，否则包装为成功结果；TypeError 与其它异常分别转换为带错误信息的失败结果。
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


# 在同步上下文中执行协程（当前已有事件循环时改用独立线程运行）
def _run_coroutine(coro: Any) -> Any:
    """在同步上下文中执行协程（已有事件循环时改用独立线程）。"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    # 已有事件循环时不能直接 asyncio.run，另起线程执行避免冲突
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


# 工具执行器：负责参数校验与实际函数调用
class ToolExecutor:
    """工具执行器：负责参数校验与实际函数调用。"""

    # 执行工具：校验参数、调用函数并返回标准结果（异常不向上抛出）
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
            # 异步工具函数在协程包装中运行，同步函数直接调用
            if inspect.iscoroutinefunction(func):
                data = _run_coroutine(func(**kwargs))
            else:
                data = func(**kwargs)
            # 工具已自行构造标准结果（可携带失败状态与数据），原样透传。
            if isinstance(data, ToolResult):
                return data
            duration = (time.perf_counter() - started) * 1000
            return success_result(tool_name, data, duration_ms=duration)
        # 参数不匹配（缺少参数或签名不符）单独提示
        except TypeError as exc:
            duration = (time.perf_counter() - started) * 1000
            logger.warning("工具参数不匹配(%s): %s", tool_name, exc)
            return error_result(tool_name, f"参数不匹配: {exc}", duration_ms=duration)
        # 其它业务异常兜底为失败结果
        except Exception as exc:  # pragma: no cover - 业务工具异常
            duration = (time.perf_counter() - started) * 1000
            logger.warning("工具执行异常(%s): %s", tool_name, exc)
            return error_result(tool_name, f"工具执行失败: {exc}", duration_ms=duration)

    # ------------------------------------------------------------------ 内部
    # 校验 JSON Schema 中声明的必填参数是否齐全且非 None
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

    # 按函数签名裁剪参数，避免 LLM 生成的冗余字段导致 TypeError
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
        # 函数接受 **kwargs 时保留全部参数，不做裁剪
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
