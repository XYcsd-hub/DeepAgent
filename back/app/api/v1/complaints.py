"""投诉管理接口模块：负责 complaints 表的列表、创建、详情、分析与处理。

实现了四个核心功能：
1. 投诉查询：分页筛选投诉记录（状态/分类/严重程度/客户/关键字），customer 仅可见本人投诉。
2. 投诉创建：创建投诉记录，customer 角色强制关联到本人客户档案。
3. 智能分析：基于规则分析与知识库生成处理方案（不落库），分析投诉分类、情绪与严重程度。
4. 投诉处理与跟踪：写入处理方案、更新投诉状态，并返回关联工单的处理进度与日志。

接口分组：
1. 列表与创建：GET/POST /complaints
2. 详情与跟踪：GET /complaints/{complaint_id}、GET /complaints/{complaint_id}/tracking
3. 分析与处理：POST /complaints/{complaint_id}/analyze、POST /complaints/{complaint_id}/solution、POST /complaints/{complaint_id}/handle

核心流程：
1. 列表查询（list_complaints）
多条件分页过滤
依赖 CurrentUser 与 Pagination，普通客户经 get_customer_id_for_user 强制限定本人客户，再调用 ComplaintService.list_complaints 分页返回。

2. 创建投诉（create_complaint）
权限校验与落库
通过 ComplaintCreator 依赖校验 complaint:create/complaint:write 权限，调用 ComplaintService.create_complaint，customer 角色自动关联本人客户档案。

3. 详情与跟踪（get_complaint / get_complaint_tracking）
访问校验与进度查询
依据 require_permissions 结果与 assert_customer_access 校验客户访问权，调用服务层返回投诉详情或关联工单跟踪信息。

4. 智能分析（generate_complaint_solution / analyze_complaint）
方案与分析生成
solution 接口基于规则与知识库生成不落库方案；analyze 接口要求 complaint:write 权限，调用 ComplaintService.analyze 输出分类、情绪、严重程度与建议。

5. 投诉处理（handle_complaint）
写入方案并更新状态
校验 complaint:write 权限后调用 ComplaintService.handle，写入处理方案、更新投诉状态并返回处理结果。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.response import ApiResponse, PageData, ok, page_result
from app.database.postgres.models import User
from app.dependencies import (
    CurrentUser,
    DbSession,
    Pagination,
    require_permissions,
)
from app.schemas.complaint import (
    ComplaintAnalyzeResponse,
    ComplaintCreate,
    ComplaintHandleRequest,
    ComplaintHandleResponse,
    ComplaintOut,
    ComplaintSolutionResponse,
    ComplaintTrackingOut,
)
from app.services.complaint_service import ComplaintService
from app.services.customer_service import CustomerService

router = APIRouter(prefix="/complaints", tags=["投诉管理"])

# 权限依赖别名：按 RBAC 权限码控制投诉读取/创建/写入
ComplaintReader = Annotated[User, Depends(require_permissions("complaint:read"))]
ComplaintCreator = Annotated[
    User, Depends(require_permissions("complaint:create", "complaint:write"))
]
ComplaintWriter = Annotated[User, Depends(require_permissions("complaint:write"))]


# 投诉列表接口：支持多条件过滤与分页
@router.get("", response_model=ApiResponse[PageData[ComplaintOut]], summary="投诉列表")
def list_complaints(
    db: DbSession,
    current_user: CurrentUser,
    pagination: Pagination,
    status_filter: str | None = Query(None, alias="status", description="投诉状态"),
    complaint_type: str | None = Query(None, description="投诉分类"),
    severity: str | None = Query(None, description="严重程度"),
    customer_id: int | None = Query(None, description="客户 ID"),
    keyword: str | None = Query(None, description="投诉编号/内容"),
) -> dict:
    """分页查询投诉记录；customer 角色仅能查看自己的投诉。"""
    # 若当前用户是普通客户，强制将查询范围限制为本人客户档案
    own_id = CustomerService(db).get_customer_id_for_user(current_user)
    if own_id is not None:
        customer_id = own_id
    CustomerService(db).assert_customer_access(current_user, customer_id)
    items, total = ComplaintService(db).list_complaints(
        page=pagination.page,
        page_size=pagination.page_size,
        status=status_filter,
        complaint_type=complaint_type,
        severity=severity,
        customer_id=customer_id,
        keyword=keyword,
    )
    return ok(
        page_result(
            [ComplaintOut.model_validate(item) for item in items],
            total,
            pagination.page,
            pagination.page_size,
        )
    )


# 创建投诉接口
@router.post(
    "",
    response_model=ApiResponse[ComplaintOut],
    status_code=status.HTTP_201_CREATED,
    summary="创建投诉",
)
def create_complaint(
    payload: ComplaintCreate,
    db: DbSession,
    current_user: CurrentUser,
    _: ComplaintCreator,
) -> dict:
    """创建投诉；customer 角色会被强制关联到本人客户档案。"""
    complaint = ComplaintService(db).create_complaint(payload, actor=current_user)
    return ok(ComplaintOut.model_validate(complaint))


# 投诉跟踪接口：返回关联工单的处理进度与日志
@router.get(
    "/{complaint_id}/tracking",
    response_model=ApiResponse[ComplaintTrackingOut],
    summary="投诉跟踪",
)
def get_complaint_tracking(
    complaint_id: int,
    db: DbSession,
    current_user: CurrentUser,
    _: ComplaintReader,
) -> dict:
    """返回投诉关联工单的处理进度、分配记录与日志。"""
    service = ComplaintService(db)
    complaint = service.get_complaint(complaint_id)
    CustomerService(db).assert_customer_access(current_user, complaint.customer_id)
    return ok(service.get_tracking(complaint_id))


# 生成投诉处理方案接口（仅生成不落库）
@router.post(
    "/{complaint_id}/solution",
    response_model=ApiResponse[ComplaintSolutionResponse],
    summary="生成投诉处理方案",
)
def generate_complaint_solution(
    complaint_id: int,
    db: DbSession,
    current_user: CurrentUser,
    _: ComplaintCreator,
) -> dict:
    """基于规则分析与知识库生成处理方案（不落库）。"""
    service = ComplaintService(db)
    complaint = service.get_complaint(complaint_id)
    CustomerService(db).assert_customer_access(current_user, complaint.customer_id)
    return ok(service.generate_solution(complaint_id))


# 投诉详情接口
@router.get(
    "/{complaint_id}", response_model=ApiResponse[ComplaintOut], summary="投诉详情"
)
def get_complaint(
    complaint_id: int, db: DbSession, current_user: CurrentUser
) -> dict:
    """按 ID 查询投诉记录。"""
    service = ComplaintService(db)
    complaint = service.get_complaint(complaint_id)
    CustomerService(db).assert_customer_access(current_user, complaint.customer_id)
    return ok(ComplaintOut.model_validate(complaint))


# 投诉分析接口：规则分析 + 可选 LLM 增强
@router.post(
    "/{complaint_id}/analyze",
    response_model=ApiResponse[ComplaintAnalyzeResponse],
    summary="分析投诉",
)
def analyze_complaint(
    complaint_id: int, db: DbSession, staff: ComplaintWriter
) -> dict:
    """规则分析投诉分类、情绪、严重程度并生成处理建议（可选 LLM 增强）。"""
    result = ComplaintService(db).analyze(complaint_id)
    return ok(result)


# 处理投诉接口：写入处理方案并更新状态
@router.post(
    "/{complaint_id}/handle",
    response_model=ApiResponse[ComplaintHandleResponse],
    summary="处理投诉",
)
def handle_complaint(
    complaint_id: int,
    payload: ComplaintHandleRequest,
    db: DbSession,
    staff: ComplaintWriter,
) -> dict:
    """写入处理方案并更新投诉状态。"""
    result = ComplaintService(db).handle(complaint_id, payload, handler=staff)
    return ok(result)
