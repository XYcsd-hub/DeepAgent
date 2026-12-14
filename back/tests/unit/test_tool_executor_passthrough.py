"""ToolExecutor 对标准结果信封的处理。"""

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
