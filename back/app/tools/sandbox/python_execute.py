"""工具：在一次性隔离容器中执行 Python 代码。

安全边界由 ``app.harness.sandbox`` 保证（禁网、只读根文件系统、非 root、
CPU/内存/进程/超时限制）；权限与高风险审批由 ``ToolManager`` 统一处理。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.harness.sandbox.sandbox_manager import sandbox_manager
from app.harness.tool_manager.tool_schema import tool
from app.tools.sandbox._result import to_tool_result

logger = logging.getLogger(__name__)

TOOL_NAME = "python_execute"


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
    """执行 Python 代码，返回标准工具结果结构。"""
    result = await asyncio.to_thread(sandbox_manager.execute, code, timeout_seconds)
    return to_tool_result(TOOL_NAME, result)


__all__ = ["python_execute"]
