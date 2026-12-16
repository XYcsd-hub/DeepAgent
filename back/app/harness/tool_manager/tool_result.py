"""工具结果标准化：统一成功/失败返回结构。

返回结构固定为::

    {"tool": str, "success": bool, "data": Any, "error": str | None, "duration_ms": float}

所有 Agent、API 层都依赖该结构判断工具调用结果。

核心功能：
1. ToolResult：标准结果信封（dict 子类），可由工具直接返回并被原样透传。
2. success_result / error_result：构造成功与失败结果。
3. is_success：判断结果是否表示成功。
4. _round_ms：耗时统一保留两位小数。

核心流程：
1. 定义结果信封（ToolResult）
提供可原样透传的结果类型
继承 dict 作为标准结果载体，工具函数直接返回该类型时由 ToolExecutor 原样透传。

2. 构造成功结果（success_result）
填充成功结构
写入 tool、success=True、data、error=None 与保留两位小数的 duration_ms。

3. 构造失败结果（error_result）
填充失败结构
将 error 转为字符串（缺省为“工具执行失败”），写入 tool、success=False、data=None、error 与 duration_ms。

4. 判定与耗时处理（is_success / _round_ms）
辅助结果判断
is_success() 判断结果是否为字典且 success 为真；_round_ms() 将耗时转为保留两位小数的浮点数，非法值回退为 0.0。
"""

from __future__ import annotations

from typing import Any


# 标准工具结果信封（可携带失败状态，供执行器原样透传）
class ToolResult(dict):
    """标准工具结果信封。

    工具函数直接返回该类型时，``ToolExecutor`` 会原样透传，不再二次包装；
    这允许工具在返回数据的同时声明失败（例如沙箱内的非零退出码）。
    """


# 耗时统一保留两位小数，非法值回退为 0.0
def _round_ms(duration_ms: float | int | None) -> float:
    """耗时统一保留两位小数。"""
    try:
        return round(float(duration_ms or 0), 2)
    except (TypeError, ValueError):
        return 0.0


# 构造成功结果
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


# 构造失败结果，error 统一转为字符串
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


# 判断工具结果是否成功（必须是字典且 success 为真）
def is_success(result: dict[str, Any] | None) -> bool:
    """判断工具结果是否成功。"""
    return bool(isinstance(result, dict) and result.get("success"))


__all__ = ["ToolResult", "success_result", "error_result", "is_success"]
