"""物流管理接口：物流列表、运单追踪与异常上报。

物流主表使用 logistics；轨迹与异常标记存放在 tracking_info（JSONB）。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.response import ApiResponse, PageData, ok, page_result
from app.database.postgres.models import User
from app.dependencies import CurrentUser, DbSession, Pagination, require_permissions
from app.schemas.logistics import (
    LogisticsAnalysisOut,
    LogisticsOut,
    ReportIssueRequest,
    ReportIssueResponse,
    TrackingResponse,
)
from app.services.customer_service import CustomerService
from app.services.logistics_service import LogisticsService
from app.services.order_service import OrderService

router = APIRouter(prefix="/logistics", tags=["物流管理"])

LogisticsWriter = Annotated[User, Depends(require_permissions("logistics:write"))]


@router.get("", response_model=ApiResponse[PageData[LogisticsOut]], summary="物流列表")
def list_logistics(
    db: DbSession,
    current_user: CurrentUser,
    pagination: Pagination,
    status_filter: str | None = Query(None, alias="status", description="物流状态"),
    order_id: int | None = Query(None, description="订单 ID"),
    is_abnormal: bool | None = Query(None, description="是否异常"),
    keyword: str | None = Query(None, description="运单号/承运商/订单号"),
) -> dict:
    """分页查询物流单；customer 角色仅能查看自己订单的物流。"""
    customer_id = CustomerService(db).get_customer_id_for_user(current_user)
    CustomerService(db).assert_customer_access(current_user, customer_id)
    service = LogisticsService(db)
    items, total = service.list_logistics(
        page=pagination.page,
        page_size=pagination.page_size,
        status=status_filter,
        order_id=order_id,
        customer_id=customer_id,
        is_abnormal=is_abnormal,
        keyword=keyword,
    )
    return ok(
        page_result(
            [service.to_out(item) for item in items],
            total,
            pagination.page,
            pagination.page_size,
        )
    )


@router.get(
    "/track/{logistics_no}",
    response_model=ApiResponse[TrackingResponse],
    summary="按单号查询物流轨迹",
)
def track_logistics(
    logistics_no: str, db: DbSession, current_user: CurrentUser
) -> dict:
    """按运单号（兼容订单号）查询物流轨迹。"""
    result = LogisticsService(db).track(logistics_no)
    order = OrderService(db).get_order(result.order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    return ok(result)


@router.get(
    "/{logistics_id}/analysis",
    response_model=ApiResponse[LogisticsAnalysisOut],
    summary="物流状态分析",
)
def analyze_logistics(
    logistics_id: int, db: DbSession, current_user: CurrentUser
) -> dict:
    """分析物流停滞时长与异常类型，给出处理建议与知识引用。"""
    service = LogisticsService(db)
    logistics = service.get_logistics(logistics_id)
    order = OrderService(db).get_order(logistics.order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    return ok(service.analyze(logistics_id))


@router.get("/{logistics_id}", response_model=ApiResponse[LogisticsOut], summary="物流详情")
def get_logistics(
    logistics_id: int, db: DbSession, current_user: CurrentUser
) -> dict:
    """按 ID 查询物流单。"""
    service = LogisticsService(db)
    logistics = service.get_logistics(logistics_id)
    order = OrderService(db).get_order(logistics.order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    return ok(service.to_out(logistics))


@router.post(
    "/{logistics_id}/report-issue",
    response_model=ApiResponse[ReportIssueResponse],
    summary="上报物流异常",
)
def report_issue(
    logistics_id: int,
    payload: ReportIssueRequest,
    db: DbSession,
    staff: LogisticsWriter,
) -> dict:
    """上报物流异常：写入 tracking_info 并更新 shipping_status。"""
    result = LogisticsService(db).report_issue(logistics_id, payload)
    return ok(result)
