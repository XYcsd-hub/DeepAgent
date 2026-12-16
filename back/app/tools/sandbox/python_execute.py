"""工具：在一次性隔离容器中执行 Python 代码（高风险，需权限 sandbox:execute）。

安全边界由 ``app.harness.sandbox`` 保证（禁网、只读根文件系统、非 root、
CPU/内存/进程/超时限制）；权限与高风险审批由 ``ToolManager`` 统一处理。
输入一段完整 Python 代码与可选超时秒数，输出标准工具结果（含 stdout、stderr
与退出码）；容器执行结束或超时后即销毁，不保留任何文件。

核心流程：
1. 参数与权限校验（@tool / ToolManager）
校验入参、权限与审批
由工具 Schema 校验 code 必填与 timeout_seconds 下限，ToolManager 校验 sandbox:execute 权限并触发高风险审批。

2. 沙箱执行（sandbox_manager.execute）
启动隔离容器运行代码
通过 asyncio.to_thread 调用 sandbox_manager.execute 在禁网、只读根文件系统、非 root 且受限资源的临时容器中以 python -I 执行代码。

3. 结果转换（to_tool_result）
生成标准工具结果
调用 to_tool_result(TOOL_NAME, result) 将 SandboxResult 转换为包含 stdout、stderr 与退出码的标准工具结果字典。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.harness.sandbox.sandbox_manager import sandbox_manager
from app.harness.tool_manager.tool_schema import tool
from app.tools.sandbox._result import to_tool_result

logger = logging.getLogger(__name__)

# 工具名称常量
TOOL_NAME = "python_execute"


# 一次性容器执行 Python 代码工具
@tool(
    name=TOOL_NAME,
    description=(
        "在隔离的临时 Docker 容器中执行一段 Python 代码，返回 stdout、stderr 与退出码。"
        "容器默认无网络、根文件系统只读、非 root，且在超时或结束后立即销毁；"
        "代码以 python -I 模式运行，适合数据计算、格式转换等一次性任务。"
        "不保留任何文件，多步任务需在一次代码中完成。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "code": {
                "type": "string",
                "description": "要执行的 Python 代码（完整脚本，单次执行）",
            },
            "timeout_seconds": {
                "type": "integer",
                "description": "执行超时秒数，默认 10，超过服务端上限时会被钳制",
                "minimum": 1,
            },
        },
        "required": ["code"],
        "additionalProperties": False,
    },
    permission="sandbox:execute",
    risk_level="critical",
    tags=["sandbox", "code", "python"],
)
async def python_execute(
    code: str, timeout_seconds: int | None = None
) -> dict[str, Any]:
    """执行 Python 代码，返回标准工具结果结构。

    参数：
        code：要执行的完整 Python 代码脚本（必填）。
        timeout_seconds：执行超时秒数（可选，默认 10，超过服务端上限会被钳制）。
    返回包含 stdout、stderr 与退出码的标准工具结果。
    """
    # 在线程中同步执行沙箱代码，避免阻塞异步事件循环
    result = await asyncio.to_thread(sandbox_manager.execute, code, timeout_seconds)
    # 把沙箱执行结果转换为标准工具结果
    return to_tool_result(TOOL_NAME, result)


__all__ = ["python_execute"]
