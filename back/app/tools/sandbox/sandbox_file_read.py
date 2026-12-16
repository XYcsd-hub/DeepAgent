"""工具：读取会话工作区文件（只读）。

读取会话工作区（/workspace）内的文本文件，路径相对工作区根目录。
属于只读操作，需要 sandbox:workspace 权限；输入会话 ID 与文件路径，
输出文本内容；超过输出上限会截断，二进制文件仅返回元数据。

核心流程：
1. 参数与权限校验（@tool / ToolManager）
校验入参与权限
由工具 Schema 校验 session_id、path 必填，ToolManager 校验 sandbox:workspace 权限。

2. 工作区访问（workspace_manager.read_text）
读取工作区文本文件
调用 workspace_manager.read_text(session_id, path) 读取文件内容，超限截断或对二进制文件返回元数据。

3. 标准结果返回（success_result / error_result）
输出标准工具结果
成功时用 success_result 返回文本内容或元数据；捕获 WorkspaceError 时用 error_result 返回错误码与信息。
"""

from __future__ import annotations

from typing import Any

from app.harness.sandbox.workspace_manager import (
    WorkspaceError,
    workspace_manager,
)
from app.harness.tool_manager.tool_result import error_result, success_result
from app.harness.tool_manager.tool_schema import tool

# 工具名称常量
TOOL_NAME = "sandbox_file_read"


# 读取工作区文件工具
@tool(
    name=TOOL_NAME,
    description=(
        "读取会话工作区内的文本文件。路径相对工作区根目录。"
        "超过输出上限会截断；二进制文件返回元数据（binary=true, content=null），"
        "二进制产物请通过下载接口获取。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "session_id": {"type": "string", "description": "会话 ID"},
            "path": {
                "type": "string",
                "description": "工作区内的相对路径，例如 input/data.csv",
            },
        },
        "required": ["session_id", "path"],
        "additionalProperties": False,
    },
    permission="sandbox:workspace",
    risk_level="low",
    tags=["sandbox", "workspace", "file"],
)
def sandbox_file_read(session_id: str, path: str) -> dict[str, Any]:
    """读取会话工作区文本文件，返回标准工具结果。

    参数：
        session_id：会话 ID（必填）。
        path：工作区内的相对路径（必填），例如 input/data.csv。
    返回文件文本内容或二进制文件元数据。
    """
    try:
        # 调用工作区管理器读取文本文件
        data = workspace_manager.read_text(session_id, path)
    except WorkspaceError as exc:
        # 文件不存在、越界或超限时返回错误结果
        return error_result(TOOL_NAME, f"{exc.code}: {exc.message}")
    return success_result(TOOL_NAME, data)


__all__ = ["sandbox_file_read"]
