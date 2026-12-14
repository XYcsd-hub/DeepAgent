"""工具：列出会话工作区文件。"""

from __future__ import annotations

from typing import Any

from app.harness.sandbox.workspace_manager import (
    WorkspaceError,
    workspace_manager,
)
from app.harness.tool_manager.tool_result import error_result, success_result
from app.harness.tool_manager.tool_schema import tool

TOOL_NAME = "sandbox_file_list"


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
    try:
        data = workspace_manager.list_files(
            session_id, path, recursive=bool(recursive)
        )
    except WorkspaceError as exc:
        return error_result(TOOL_NAME, f"{exc.code}: {exc.message}")
    return success_result(TOOL_NAME, data)


__all__ = ["sandbox_file_list"]
