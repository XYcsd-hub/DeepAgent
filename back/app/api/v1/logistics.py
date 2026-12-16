"""物流管理接口：物流列表、运单追踪与异常上报。

物流主表使用 logistics；轨迹与异常标记存放在 tracking_info（JSONB）。

核心功能：
1. 物流查询：分页列出物流单，并按运单号（兼容订单号）或 ID 查询物流轨迹与详情。
2. 权限隔离：customer 角色仅能查看自己订单关联的物流。
3. 状态分析：分析物流停滞时长与异常类型，给出处理建议与知识引用。
4. 异常上报：写入 tracking_info 并更新 shipping_status。

接口分组：
1. 物流查询：GET /logistics、GET /logistics/track/{logistics_no}、GET /logistics/{logistics_id}
2. 分析与上报：GET /logistics/{logistics_id}/analysis、POST /logistics/{logistics_id}/report-issue

核心流程：
1. 列表查询（list_logistics）
客户范围隔离与分页
依赖 CurrentUser，经 get_customer_id_for_user 获取客户 ID 并用 assert_customer_access 校验，调用 LogisticsService.list_logistics 分页返回。

2. 轨迹与详情查询（track_logistics / get_logistics）
按单号/ID 查询
调用 LogisticsService.track 或 get_logistics 获取数据，再通过关联订单的 customer_id 执行 assert_customer_access 校验访问权限后返回。

3. 状态分析（analyze_logistics）
停滞与异常分析
先校验关联订单客户访问权，再调用 LogisticsService.analyze 分析停滞时长、异常类型并给出处理建议与知识引用。

4. 异常上报（report_issue）
写入异常并更新状态
通过 LogisticsWriter 依赖校验 logistics:write 权限，调用 LogisticsService.report_issue 写入 tracking_info 并更新 shipping_status。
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

# 物流异常上报写入权限依赖
LogisticsWriter = Annotated[User, Depends(require_permissions("logistics:write"))]


# 物流列表接口：支持按状态、订单、异常标记与关键字过滤，分页返回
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
    # 获取当前用户对应的客户 ID（非客户角色返回 None）
    customer_id = CustomerService(db).get_customer_id_for_user(current_user)
    # 校验当前用户是否有权访问该客户维度数据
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
    # 将模型对象转换为输出结构并组装分页结果
    return ok(
        page_result(
            [service.to_out(item) for item in items],
            total,
            pagination.page,
            pagination.page_size,
        )
    )


# 按物流单号（兼容订单号）查询物流轨迹接口
@router.get(
    "/track/{logistics_no}",
    response_model=ApiResponse[TrackingResponse],
    summary="按单号查询物流轨迹",
)
def track_logistics(
    logistics_no: str, db: DbSession, current_user: CurrentUser
) -> dict:
    """按运单号（兼容订单号）查询物流轨迹。"""
    # 先查轨迹，再根据关联订单校验客户访问权限
    result = LogisticsService(db).track(logistics_no)
    order = OrderService(db).get_order(result.order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    return ok(result)


# 物流状态分析接口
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
    # 根据物流单关联的订单校验访问权限
    order = OrderService(db).get_order(logistics.order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    return ok(service.analyze(logistics_id))


# 物流详情接口
@router.get("/{logistics_id}", response_model=ApiResponse[LogisticsOut], summary="物流详情")
def get_logistics(
    logistics_id: int, db: DbSession, current_user: CurrentUser
) -> dict:
    """按 ID 查询物流单。"""
    service = LogisticsService(db)
    logistics = service.get_logistics(logistics_id)
    # 根据物流单关联的订单校验访问权限
    order = OrderService(db).get_order(logistics.order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    return ok(service.to_out(logistics))


# 上报物流异常接口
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
