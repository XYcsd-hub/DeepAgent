"""ToolExecutor 对标准结果信封的处理。

核心流程：
1. 构造工具规格（_spec）
包装测试函数
将测试函数包装为名为 sample 的 ToolSpec 供 ToolExecutor 执行。

2. 标准结果信封透传（test_standard_result_envelope_is_passed_through）
验证不二次包装
工具函数直接返回 error_result，断言执行结果保留 tool/success/error 原值。

3. 普通字典包装（test_plain_dict_is_still_wrapped_as_success）
验证兼容既有约定
工具函数返回普通 dict，断言执行结果 success=True 且 data 为原字典。
"""

from __future__ import annotations

from app.harness.tool_manager.tool_executor import ToolExecutor
from app.harness.tool_manager.tool_result import error_result
from app.harness.tool_manager.tool_schema import ToolSpec


def _spec(func) -> ToolSpec:
    return ToolSpec(name="sample", description="", func=func)


def test_standard_result_envelope_is_passed_through() -> None:
    """工具直接返回标准结果时，不再被二次包装。"""

    def tool_func() -> dict:
        return error_result("sample", "boom", duration_ms=3.0)

    result = ToolExecutor().execute(_spec(tool_func), {})

    assert result["tool"] == "sample"
    assert result["success"] is False
    assert result["error"] == "boom"


def test_plain_dict_is_still_wrapped_as_success() -> None:
    """普通 dict 返回值仍按既有约定包装为成功结果。"""

    def tool_func() -> dict:
        return {"value": 1}

    result = ToolExecutor().execute(_spec(tool_func), {})

    assert result["success"] is True
    assert result["data"] == {"value": 1}
