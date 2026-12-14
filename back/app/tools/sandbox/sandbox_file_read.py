"""工具：读取会话工作区文件。"""

from __future__ import annotations

from typing import Any

from app.harness.sandbox.workspace_manager import (
    WorkspaceError,
    workspace_manager,
)
from app.harness.tool_manager.tool_result import error_result, success_result
from app.harness.tool_manager.tool_schema import tool

TOOL_NAME = "sandbox_file_read"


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
    try:
        data = workspace_manager.read_text(session_id, path)
    except WorkspaceError as exc:
        return error_result(TOOL_NAME, f"{exc.code}: {exc.message}")
    return success_result(TOOL_NAME, data)


__all__ = ["sandbox_file_read"]
