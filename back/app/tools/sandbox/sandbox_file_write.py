"""工具：写入会话工作区文件（写操作，中风险，需权限 sandbox:workspace）。

把文本内容以 UTF-8 编码写入会话工作区（/workspace）文件，并自动创建父目录。
输入会话 ID、相对路径与文本内容，受单文件大小与工作区总容量限制；
输出写入结果与文件大小等信息。

核心流程：
1. 参数与权限校验（@tool / ToolManager）
校验入参与权限
由工具 Schema 校验 session_id、path、content 必填，ToolManager 校验 sandbox:workspace 权限与中风险审批。

2. 工作区写入（workspace_manager.write_text）
写文件并创建父目录
调用 workspace_manager.write_text(session_id, path, content) 以 UTF-8 写入文本，自动创建父目录并校验单文件大小与工作区容量。

3. 标准结果返回（success_result / error_result）
输出标准工具结果
成功时用 success_result 返回写入结果与文件信息；捕获 WorkspaceError 时用 error_result 返回错误码与信息。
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
TOOL_NAME = "sandbox_file_write"


# 写入工作区文件工具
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
    """写入会话工作区文本文件，返回标准工具结果。

    参数：
        session_id：会话 ID（必填）。
        path：工作区内的相对路径（必填），例如 output/notes.txt。
        content：写入的 UTF-8 文本内容（必填）。
    返回写入结果与文件信息。
    """
    try:
        # 调用工作区管理器写入文本并自动创建父目录
        data = workspace_manager.write_text(session_id, path, content)
    except WorkspaceError as exc:
        # 路径非法、超出容量限制等异常时返回错误结果
        return error_result(TOOL_NAME, f"{exc.code}: {exc.message}")
    return success_result(TOOL_NAME, data)


__all__ = ["sandbox_file_write"]
