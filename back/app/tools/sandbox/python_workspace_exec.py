"""工具：在挂载会话工作区的隔离容器中执行 Python 代码（高风险，需权限 sandbox:execute）。

输入会话 ID、一段完整 Python 代码与可选超时秒数，输出标准工具结果
（含 stdout、stderr 与退出码）；/workspace 目录读写挂载，文件可在会话内保留。
与 ``python_execute`` 的区别：

* 工作区 ``/workspace`` 读写挂载，文件在会话内保留；
* 使用预装 pandas/matplotlib 的工作区镜像；
* 执行期间有工作区配额看门狗；
* 仍然默认禁网、只读根文件系统、非 root，且不挂载真实项目目录。

核心流程：
1. 参数与权限校验（@tool / ToolManager）
校验入参、权限与审批
由工具 Schema 校验 session_id、code 必填与 timeout_seconds 下限，ToolManager 校验 sandbox:execute 权限并触发高风险审批。

2. 工作区准备（workspace_manager.ensure）
创建或校验会话工作区
调用 workspace_manager.ensure(session_id) 获取工作区本地路径，失败时通过 error_result 返回 WorkspaceError 错误码与信息。

3. 沙箱执行（sandbox_manager.execute）
挂载工作区运行代码
通过 asyncio.to_thread 调用 sandbox_manager.execute，挂载工作区路径并使用 workspace_image 在隔离容器中以 python -I 执行代码。

4. 结果转换（to_tool_result）
生成标准工具结果
调用 to_tool_result(TOOL_NAME, result) 把 SandboxResult 转换为包含 stdout、stderr 与退出码的标准工具结果字典。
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

# 工具名称常量
TOOL_NAME = "python_workspace_exec"


# 会话工作区容器执行 Python 代码工具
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
    """在工作区容器中执行代码，返回标准工具结果。

    参数：
        code：要执行的完整 Python 代码脚本（必填）。
        session_id：会话 ID，用于定位工作区（必填）。
        timeout_seconds：执行超时秒数（可选，默认 10，超过服务端上限会被钳制）。
    返回包含 stdout、stderr 与退出码的标准工具结果。
    """
    try:
        # 确保会话工作区存在并取得其本地路径
        workspace_path = workspace_manager.ensure(session_id)
    except WorkspaceError as exc:
        # 工作区创建或校验失败时返回错误结果
        return error_result(TOOL_NAME, f"{exc.code}: {exc.message}")

    # 在线程中挂载工作区并执行沙箱代码，避免阻塞事件循环
    result = await asyncio.to_thread(
        sandbox_manager.execute,
        code,
        timeout_seconds,
        workspace_path=workspace_path,
        image=sandbox_manager.config.workspace_image,
    )
    # 把沙箱执行结果转换为标准工具结果
    return to_tool_result(TOOL_NAME, result)


__all__ = ["python_workspace_exec"]
