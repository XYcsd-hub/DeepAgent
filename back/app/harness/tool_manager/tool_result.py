"""工具结果标准化：统一成功/失败返回结构。

返回结构固定为::

    {"tool": str, "success": bool, "data": Any, "error": str | None, "duration_ms": float}

所有 Agent、API 层都依赖该结构判断工具调用结果。
"""

from __future__ import annotations

from typing import Any


class ToolResult(dict):
    """标准工具结果信封。

    工具函数直接返回该类型时，``ToolExecutor`` 会原样透传，不再二次包装；
    这允许工具在返回数据的同时声明失败（例如沙箱内的非零退出码）。
    """


def _round_ms(duration_ms: float | int | None) -> float:
    """耗时统一保留两位小数。"""
    try:
        return round(float(duration_ms or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def success_result(
    tool: str, data: Any, duration_ms: float = 0.0
) -> dict[str, Any]:
    """构造成功结果。"""
    return ToolResult(
        {
            "tool": str(tool or ""),
            "success": True,
            "data": data,
            "error": None,
            "duration_ms": _round_ms(duration_ms),
        }
    )


def error_result(
    tool: str, error: Any, duration_ms: float = 0.0
) -> dict[str, Any]:
    """构造失败结果，``error`` 统一转为字符串。"""
    message = error if isinstance(error, str) else str(error or "工具执行失败")
    return ToolResult(
        {
            "tool": str(tool or ""),
            "success": False,
            "data": None,
            "error": message,
            "duration_ms": _round_ms(duration_ms),
        }
    )


def is_success(result: dict[str, Any] | None) -> bool:
    """判断工具结果是否成功。"""
    return bool(isinstance(result, dict) and result.get("success"))


__all__ = ["ToolResult", "success_result", "error_result", "is_success"]
