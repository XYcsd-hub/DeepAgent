"""沙箱管理接口：运行状态、只读配置、执行记录与工作区文件。

执行入口复用 ``POST /api/v1/tools/{tool}/execute``，以便统一经过权限校验与
高风险审批；本模块只负责运行时状态与会话工作区的管理。

核心功能：
1. 状态与配置：查看沙箱运行状态（Docker 可用性、镜像就绪、容器数与统计）与只读配置。
2. 执行记录：分页查询沙箱工具的执行日志。
3. 工作区管理：查看工作区概览、列出/上传/下载/删除文件，以及删除整个工作区。

接口分组：
1. 状态接口：GET /sandbox/status、GET /sandbox/config、GET /sandbox/executions
2. 工作区接口：GET /sandbox/workspaces/{session_id}、GET/POST/DELETE /sandbox/workspaces/{session_id}/files、GET /sandbox/workspaces/{session_id}/files/download、DELETE /sandbox/workspaces/{session_id}

核心流程：
1. 错误映射（_workspace_error）
工作区异常转换
将 WorkspaceError 按错误码转换：FILE_NOT_FOUND 映射为 NotFoundError，其余映射为 BusinessError。

2. 状态与配置查询（status / config）
运行时信息读取
要求 StaffUser 登录态；status 先清理过期工作区再调用 sandbox_manager.status，config 调用 config_dict 返回只读配置。

3. 执行记录查询（executions）
沙箱日志分页
接收 run_id、tool_name、status 与分页参数，调用 monitor_service.tool_logs 分页返回沙箱工具执行日志。

4. 工作区管理（workspace_info / workspace_files / workspace_upload / workspace_download / workspace_delete_file / workspace_delete）
会话文件操作
校验 StaffUser 后调用 workspace_manager 对应方法；上传校验文件名与大小上限，下载通过 resolve 校验路径并返回 FileResponse，工作区错误统一经 _workspace_error 转换。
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


# 将工作区错误码转换为对应的 API 异常
def _workspace_error(exc: WorkspaceError) -> Exception:
    """把工作区错误码映射为 API 异常。"""
    message = f"{exc.code}: {exc.message}"
    # 文件不存在映射为 404，其余业务错误映射为 BusinessError
    if exc.code == "FILE_NOT_FOUND":
        return NotFoundError(message)
    return BusinessError(message)


# 沙箱状态接口
@router.get("/status", summary="沙箱状态")
def status(user: StaffUser) -> dict[str, Any]:
    """Docker 可用性、镜像是否就绪、运行中容器数与累计统计。"""
    try:
        # 查询状态前先清理过期工作区，清理失败不影响状态查询
        workspace_manager.cleanup_expired()
    except Exception:  # pragma: no cover - 清理失败不影响状态查询
        pass
    return ok(sandbox_manager.status())


# 沙箱只读配置接口
@router.get("/config", summary="沙箱配置")
def config(user: StaffUser) -> dict[str, Any]:
    """只读沙箱配置（不含任何敏感信息）。"""
    return ok(sandbox_manager.config_dict())


# 沙箱执行记录接口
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
# 工作区概览接口
@router.get("/workspaces/{session_id}", summary="工作区概览")
def workspace_info(session_id: str, user: StaffUser) -> dict[str, Any]:
    try:
        return ok(workspace_manager.info(session_id))
    except WorkspaceError as exc:
        # 将工作区内部错误转换为 API 异常
        raise _workspace_error(exc) from exc


# 工作区文件列表接口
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
        # 将工作区内部错误转换为 API 异常
        raise _workspace_error(exc) from exc


# 上传文件到工作区接口
@router.post("/workspaces/{session_id}/files", summary="上传文件到工作区")
async def workspace_upload(
    session_id: str,
    user: StaffUser,
    file: UploadFile = File(...),
    path: str | None = Query(default=None, description="目标相对路径"),
) -> dict[str, Any]:
    # 只保留文件名部分，并统一处理 Windows 路径分隔符
    filename = PurePosixPath(
        str(file.filename or "").replace("\\", "/")
    ).name
    # 缺少文件名时拒绝上传
    if not filename:
        raise BusinessError("上传文件缺少文件名")
    # 未指定目标路径时默认放入 input 目录
    target = path or f"input/{filename}"
    limit = workspace_manager.config.workspace_max_file_bytes
    # 多读 1 字节用于判断是否超过大小上限
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        raise BusinessError(f"文件超过大小上限（{limit} 字节）")
    try:
        return ok(workspace_manager.write_bytes(session_id, target, raw))
    except WorkspaceError as exc:
        # 将工作区内部错误转换为 API 异常
        raise _workspace_error(exc) from exc


# 下载工作区文件接口
@router.get(
    "/workspaces/{session_id}/files/download", summary="下载工作区文件"
)
def workspace_download(
    session_id: str,
    user: StaffUser,
    path: str = Query(..., description="工作区相对路径"),
) -> FileResponse:
    try:
        # 解析并校验文件路径，要求文件必须存在
        file_path = workspace_manager.resolve(
            session_id, path, must_exist=True
        )
    except WorkspaceError as exc:
        # 将工作区内部错误转换为 API 异常
        raise _workspace_error(exc) from exc
    # 目标不是普通文件时返回 404
    if not file_path.is_file():
        raise NotFoundError(f"文件不存在: {path}")
    # 以二进制流形式返回文件内容
    return FileResponse(
        str(file_path),
        filename=file_path.name,
        media_type="application/octet-stream",
    )


# 删除工作区文件接口
@router.delete("/workspaces/{session_id}/files", summary="删除工作区文件")
def workspace_delete_file(
    session_id: str,
    user: StaffUser,
    path: str = Query(..., description="工作区相对路径"),
) -> dict[str, Any]:
    try:
        return ok(workspace_manager.delete(session_id, path))
    except WorkspaceError as exc:
        # 将工作区内部错误转换为 API 异常
        raise _workspace_error(exc) from exc


# 删除整个工作区接口
@router.delete("/workspaces/{session_id}", summary="删除工作区")
def workspace_delete(session_id: str, user: StaffUser) -> dict[str, Any]:
    try:
        return ok(workspace_manager.delete_workspace(session_id))
    except WorkspaceError as exc:
        # 将工作区内部错误转换为 API 异常
        raise _workspace_error(exc) from exc


__all__ = ["router"]
