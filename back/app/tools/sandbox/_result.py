"""沙箱工具共用的结果转换。

提供把沙箱执行结果 ``SandboxResult`` 统一转换为标准工具结果字典的辅助函数，
供代码执行类沙箱工具复用，保证成功与失败返回结构一致。

核心流程：
1. 结果序列化（SandboxResult.to_dict）
转换沙箱结果
调用 result.to_dict() 把 SandboxResult 转为包含 stdout、stderr、退出码等信息的字典。

2. 成功分支处理（success_result）
构造成功结果
当 result.success 为真时调用 success_result 返回标准成功工具结果，并附带 duration_ms。

3. 失败分支处理（error_result）
构造错误结果
执行失败时调用 error_result 生成错误结果，错误信息取 result.error 或默认提示，并附带 duration_ms。

4. 错误类型区分（error_code）
区分业务与基建故障
当 error_code 为空即程序非零退出时保留完整 data 输出；存在 error_code 的基建故障不附带 data。
"""

from __future__ import annotations

from typing import Any

from app.harness.sandbox.sandbox_result import SandboxResult
from app.harness.tool_manager.tool_result import error_result, success_result


# 把沙箱执行结果转换为标准工具结果
def to_tool_result(tool_name: str, result: SandboxResult) -> dict[str, Any]:
    """把 ``SandboxResult`` 转换为标准工具结果。

    参数：
        tool_name：工具名称。
        result：沙箱执行结果对象。
    返回成功或失败的标准工具结果字典。
    程序非零退出（无 ``error_code``）时保留完整输出与退出码；
    基建故障（有 ``error_code``）时 ``data`` 为空。
    """
    # 先转换为字典，供成功与失败结果复用
    data = result.to_dict()
    # 执行成功直接返回成功结果
    if result.success:
        return success_result(tool_name, data, duration_ms=result.duration_ms)
    # 执行失败构造错误结果
    payload = error_result(
        tool_name, result.error or "沙箱执行失败", duration_ms=result.duration_ms
    )
    # 程序非零退出属于业务输出，保留完整数据；基建故障则不附带 data
    if result.error_code is None:
        payload["data"] = data
    return payload


__all__ = ["to_tool_result"]
