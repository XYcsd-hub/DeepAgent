"""工具：在挂载会话工作区的隔离容器中执行 Python 代码。

与 ``python_execute`` 的区别：

* 工作区 ``/workspace`` 读写挂载，文件在会话内保留；
* 使用预装 pandas/matplotlib 的工作区镜像；
* 执行期间有工作区配额看门狗；
* 仍然默认禁网、只读根文件系统、非 root，且不挂载真实项目目录。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.harness.sandbox.sandbox_manager import sandbox_manager
from app.harness.sandbox.workspace_manager import (
    WorkspaceError,
    workspace_manager,
)
from app.harness.tool_manager.tool_result import error_result
from app.harness.tool_manager.tool_schema import tool
from app.tools.sandbox._result import to_tool_result

logger = logging.getLogger(__name__)

TOOL_NAME = "python_workspace_exec"


@tool(
    name=TOOL_NAME,
    description=(
        "在挂载会话工作区的隔离容器中执行 Python 代码，返回 stdout、stderr 与退出码。"
        "工作区路径为 /workspace（读写），可读写文件、分析 CSV、用 matplotlib 生成图表；"
        "文件在会话内保留。容器默认无网络、根文件系统只读、非 root，"
        "不挂载项目源码与密钥。代码以 python -I 运行，超时或结束后容器销毁。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "session_id": {
                "type": "string",
                "description": "会话 ID，用于定位工作区（字母、数字、下划线、短横线）",
            },
            "code": {
                "type": "string",
                "description": "要执行的 Python 代码；文件请写入 /workspace/output",
            },
            "timeout_seconds": {
                "type": "integer",
                "description": "执行超时秒数，默认 10，超过服务端上限时会被钳制",
                "minimum": 1,
            },
        },
        "required": ["session_id", "code"],
        "additionalProperties": False,
    },
    permission="sandbox:execute",
    risk_level="critical",
    tags=["sandbox", "workspace", "python"],
)
async def python_workspace_exec(
    code: str,
    session_id: str,
    timeout_seconds: int | None = None,
) -> dict[str, Any]:
    """在工作区容器中执行代码，返回标准工具结果。"""
    try:
        workspace_path = workspace_manager.ensure(session_id)
    except WorkspaceError as exc:
        return error_result(TOOL_NAME, f"{exc.code}: {exc.message}")

    result = await asyncio.to_thread(
        sandbox_manager.execute,
        code,
        timeout_seconds,
        workspace_path=workspace_path,
        image=sandbox_manager.config.workspace_image,
    )
    return to_tool_result(TOOL_NAME, result)


__all__ = ["python_workspace_exec"]
