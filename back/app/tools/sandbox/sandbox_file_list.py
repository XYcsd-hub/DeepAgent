"""工具：列出会话工作区文件（只读）。

读取会话工作区（/workspace）中的文件与目录列表，支持指定子目录与是否递归。
属于只读操作，需要 sandbox:workspace 权限；输入会话 ID、相对路径与递归开关，
输出文件的相对路径、大小、类型与修改时间。

核心流程：
1. 参数与权限校验（@tool / ToolManager）
校验入参与权限
由工具 Schema 校验 session_id 必填及 path、recursive 类型，ToolManager 校验 sandbox:workspace 权限。

2. 工作区访问（workspace_manager.list_files）
列举文件与目录
在 try 块中调用 workspace_manager.list_files(session_id, path, recursive=bool(recursive)) 获取工作区文件列表。

3. 标准结果返回（success_result / error_result）
输出标准工具结果
成功时用 success_result 返回文件列表；捕获 WorkspaceError 时用 error_result 返回错误码与信息。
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
TOOL_NAME = "sandbox_file_list"


# 列出工作区文件工具
@tool(
    name=TOOL_NAME,
    description=(
        "列出会话工作区中的文件与目录，返回相对路径、大小、类型与修改时间。"
        "path 默认为工作区根目录，recursive=true 时递归列出。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "session_id": {"type": "string", "description": "会话 ID"},
            "path": {
                "type": "string",
                "description": "工作区内的相对目录，默认 .",
            },
            "recursive": {
                "type": "boolean",
                "description": "是否递归列出，默认 false",
            },
        },
        "required": ["session_id"],
        "additionalProperties": False,
    },
    permission="sandbox:workspace",
    risk_level="low",
    tags=["sandbox", "workspace", "file"],
)
def sandbox_file_list(
    session_id: str, path: str = ".", recursive: bool = False
) -> dict[str, Any]:
    """列出会话工作区文件，返回标准工具结果。

    参数：
        session_id：会话 ID（必填）。
        path：工作区内的相对目录，默认 "."。
        recursive：是否递归列出，默认 False。
    返回文件与目录列表（相对路径、大小、类型与修改时间）。
    """
    try:
        # 调用工作区管理器列举文件
        data = workspace_manager.list_files(
            session_id, path, recursive=bool(recursive)
        )
    except WorkspaceError as exc:
        # 路径非法或工作区异常时返回错误结果
        return error_result(TOOL_NAME, f"{exc.code}: {exc.message}")
    return success_result(TOOL_NAME, data)


__all__ = ["sandbox_file_list"]
