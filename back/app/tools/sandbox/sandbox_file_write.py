"""工具：写入会话工作区文件。"""

from __future__ import annotations

from typing import Any

from app.harness.sandbox.workspace_manager import (
    WorkspaceError,
    workspace_manager,
)
from app.harness.tool_manager.tool_result import error_result, success_result
from app.harness.tool_manager.tool_schema import tool

TOOL_NAME = "sandbox_file_write"


@tool(
    name=TOOL_NAME,
    description=(
        "把文本内容写入会话工作区文件（UTF-8），自动创建父目录。"
        "路径相对工作区根目录，例如 input/data.csv、output/report.txt；"
        "受单文件大小与工作区总容量限制。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "session_id": {"type": "string", "description": "会话 ID"},
            "path": {
                "type": "string",
                "description": "工作区内的相对路径，例如 output/notes.txt",
            },
            "content": {"type": "string", "description": "UTF-8 文本内容"},
        },
        "required": ["session_id", "path", "content"],
        "additionalProperties": False,
    },
    permission="sandbox:workspace",
    risk_level="medium",
    tags=["sandbox", "workspace", "file"],
)
def sandbox_file_write(session_id: str, path: str, content: str) -> dict[str, Any]:
    try:
        data = workspace_manager.write_text(session_id, path, content)
    except WorkspaceError as exc:
        return error_result(TOOL_NAME, f"{exc.code}: {exc.message}")
    return success_result(TOOL_NAME, data)


__all__ = ["sandbox_file_write"]
