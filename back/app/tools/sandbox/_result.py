"""沙箱工具共用的结果转换。"""

from __future__ import annotations

from typing import Any

from app.harness.sandbox.sandbox_result import SandboxResult
from app.harness.tool_manager.tool_result import error_result, success_result


def to_tool_result(tool_name: str, result: SandboxResult) -> dict[str, Any]:
    """把 ``SandboxResult`` 转换为标准工具结果。

    程序非零退出（无 ``error_code``）时保留完整输出与退出码；
    基建故障（有 ``error_code``）时 ``data`` 为空。
    """
    data = result.to_dict()
    if result.success:
        return success_result(tool_name, data, duration_ms=result.duration_ms)
    payload = error_result(
        tool_name, result.error or "沙箱执行失败", duration_ms=result.duration_ms
    )
    if result.error_code is None:
        payload["data"] = data
    return payload


__all__ = ["to_tool_result"]
