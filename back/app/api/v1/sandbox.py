"""沙箱管理接口：运行状态、只读配置、执行记录与工作区文件。

执行入口复用 ``POST /api/v1/tools/{tool}/execute``，以便统一经过权限校验与
高风险审批；本模块只负责运行时状态与会话工作区的管理。
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from fastapi import APIRouter, File, Query, UploadFile
from fastapi.responses import FileResponse

from app.core.exceptions import BusinessError, NotFoundError
from app.core.response import ok
from app.dependencies import StaffUser
from app.harness.sandbox.sandbox_manager import sandbox_manager
from app.harness.sandbox.workspace_manager import (
    WorkspaceError,
    workspace_manager,
)
from app.services import monitor_service

router = APIRouter(prefix="/sandbox", tags=["沙箱管理"])


def _workspace_error(exc: WorkspaceError) -> Exception:
    """把工作区错误码映射为 API 异常。"""
    message = f"{exc.code}: {exc.message}"
    if exc.code == "FILE_NOT_FOUND":
        return NotFoundError(message)
    return BusinessError(message)


@router.get("/status", summary="沙箱状态")
def status(user: StaffUser) -> dict[str, Any]:
    """Docker 可用性、镜像是否就绪、运行中容器数与累计统计。"""
    try:
        workspace_manager.cleanup_expired()
    except Exception:  # pragma: no cover - 清理失败不影响状态查询
        pass
    return ok(sandbox_manager.status())


@router.get("/config", summary="沙箱配置")
def config(user: StaffUser) -> dict[str, Any]:
    """只读沙箱配置（不含任何敏感信息）。"""
    return ok(sandbox_manager.config_dict())


@router.get("/executions", summary="沙箱执行记录")
def executions(
    user: StaffUser,
    run_id: str | None = Query(default=None, description="运行 ID"),
    tool_name: str = Query(
        default="python_workspace_exec", description="沙箱工具名称"
    ),
    status: str | None = Query(default=None, description="执行状态"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
) -> dict[str, Any]:
    """分页查询沙箱工具的执行日志。"""
    return ok(
        monitor_service.tool_logs(
            run_id=run_id,
            tool_name=tool_name,
            status=status,
            page=page,
            page_size=page_size,
        )
    )


# ---------------------------------------------------------------------- 工作区
@router.get("/workspaces/{session_id}", summary="工作区概览")
def workspace_info(session_id: str, user: StaffUser) -> dict[str, Any]:
    try:
        return ok(workspace_manager.info(session_id))
    except WorkspaceError as exc:
        raise _workspace_error(exc) from exc


@router.get("/workspaces/{session_id}/files", summary="工作区文件列表")
def workspace_files(
    session_id: str,
    user: StaffUser,
    path: str = Query(default=".", description="工作区相对目录"),
    recursive: bool = Query(default=False, description="是否递归"),
) -> dict[str, Any]:
    try:
        return ok(
            workspace_manager.list_files(session_id, path, recursive=recursive)
        )
    except WorkspaceError as exc:
        raise _workspace_error(exc) from exc


@router.post("/workspaces/{session_id}/files", summary="上传文件到工作区")
async def workspace_upload(
    session_id: str,
    user: StaffUser,
    file: UploadFile = File(...),
    path: str | None = Query(default=None, description="目标相对路径"),
) -> dict[str, Any]:
    filename = PurePosixPath(
        str(file.filename or "").replace("\\", "/")
    ).name
    if not filename:
        raise BusinessError("上传文件缺少文件名")
    target = path or f"input/{filename}"
    limit = workspace_manager.config.workspace_max_file_bytes
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        raise BusinessError(f"文件超过大小上限（{limit} 字节）")
    try:
        return ok(workspace_manager.write_bytes(session_id, target, raw))
    except WorkspaceError as exc:
        raise _workspace_error(exc) from exc


@router.get(
    "/workspaces/{session_id}/files/download", summary="下载工作区文件"
)
def workspace_download(
    session_id: str,
    user: StaffUser,
    path: str = Query(..., description="工作区相对路径"),
) -> FileResponse:
    try:
        file_path = workspace_manager.resolve(
            session_id, path, must_exist=True
        )
    except WorkspaceError as exc:
        raise _workspace_error(exc) from exc
    if not file_path.is_file():
        raise NotFoundError(f"文件不存在: {path}")
    return FileResponse(
        str(file_path),
        filename=file_path.name,
        media_type="application/octet-stream",
    )


@router.delete("/workspaces/{session_id}/files", summary="删除工作区文件")
def workspace_delete_file(
    session_id: str,
    user: StaffUser,
    path: str = Query(..., description="工作区相对路径"),
) -> dict[str, Any]:
    try:
        return ok(workspace_manager.delete(session_id, path))
    except WorkspaceError as exc:
        raise _workspace_error(exc) from exc


@router.delete("/workspaces/{session_id}", summary="删除工作区")
def workspace_delete(session_id: str, user: StaffUser) -> dict[str, Any]:
    try:
        return ok(workspace_manager.delete_workspace(session_id))
    except WorkspaceError as exc:
        raise _workspace_error(exc) from exc


__all__ = ["router"]
