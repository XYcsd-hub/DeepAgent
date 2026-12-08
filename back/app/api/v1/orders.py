"""订单管理接口：查询、创建、修改、取消与状态时间线。

订单主表使用 orders，商品明细使用 order_items，支付使用 payments。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.response import ApiResponse, PageData, ok, page_result
from app.database.postgres.models import User
from app.dependencies import CurrentUser, DbSession, Pagination, require_permissions
from app.schemas.after_sales import (
    AfterSalesAnalysisOut,
    AfterSalesAnalysisRequest,
)
from app.schemas.order import (
    OrderCancelRequest,
    OrderCancelResponse,
    OrderCreate,
    OrderOut,
    OrderTimelineResponse,
    OrderUpdate,
)
from app.services.after_sales_service import AfterSalesService
from app.services.customer_service import CustomerService
from app.services.order_service import OrderService

router = APIRouter(prefix="/orders", tags=["订单管理"])

OrderWriter = Annotated[User, Depends(require_permissions("order:write"))]


@router.get("", response_model=ApiResponse[PageData[OrderOut]], summary="订单列表")
def list_orders(
    db: DbSession,
    current_user: CurrentUser,
    pagination: Pagination,
    status_filter: str | None = Query(None, alias="status", description="订单状态"),
    customer_id: int | None = Query(None, description="客户 ID"),
    keyword: str | None = Query(None, description="订单号/客户手机号/姓名"),
) -> dict:
    """分页查询订单；customer 角色自动限制为自己的订单。"""
    own_id = CustomerService(db).get_customer_id_for_user(current_user)
    if own_id is not None:
        customer_id = own_id
    CustomerService(db).assert_customer_access(current_user, customer_id)
    service = OrderService(db)
    items, total = service.list_orders(
        page=pagination.page,
        page_size=pagination.page_size,
        status=status_filter,
        customer_id=customer_id,
        keyword=keyword,
    )
    return ok(
        page_result(
            service.to_out_many(items),
            total,
            pagination.page,
            pagination.page_size,
        )
    )


@router.post(
    "",
    response_model=ApiResponse[OrderOut],
    status_code=status.HTTP_201_CREATED,
    summary="创建订单",
)
def create_order(payload: OrderCreate, db: DbSession, staff: OrderWriter) -> dict:
    """创建订单，订单号为空时自动生成；商品写入 order_items。"""
    service = OrderService(db)
    order = service.create_order(payload)
    return ok(service.to_out(order))


@router.get("/{order_id}", response_model=ApiResponse[OrderOut], summary="订单详情")
def get_order(order_id: int, db: DbSession, current_user: CurrentUser) -> dict:
    """按 ID 查询订单。"""
    service = OrderService(db)
    order = service.get_order(order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    return ok(service.to_out(order))


@router.put("/{order_id}", response_model=ApiResponse[OrderOut], summary="更新订单")
def update_order(
    order_id: int, payload: OrderUpdate, db: DbSession, staff: OrderWriter
) -> dict:
    """修改订单。"""
    service = OrderService(db)
    order = service.update_order(order_id, payload)
    return ok(service.to_out(order))


@router.post(
    "/{order_id}/cancel",
    response_model=ApiResponse[OrderCancelResponse],
    summary="取消订单",
)
def cancel_order(
    order_id: int,
    db: DbSession,
    staff: OrderWriter,
    payload: OrderCancelRequest | None = None,
) -> dict:
    """取消订单：仅待付款/已付款订单允许取消。"""
    result = OrderService(db).cancel_order(order_id, payload)
    return ok(result)


@router.get(
    "/{order_id}/timeline",
    response_model=ApiResponse[OrderTimelineResponse],
    summary="订单状态时间线",
)
def get_order_timeline(
    order_id: int, db: DbSession, current_user: CurrentUser
) -> dict:
    """返回订单状态节点数组。"""
    service = OrderService(db)
    order = service.get_order(order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    return ok(service.get_timeline(order_id))


@router.post(
    "/{order_id}/after-sales-analysis",
    response_model=ApiResponse[AfterSalesAnalysisOut],
    summary="售后问题分析",
)
def analyze_after_sales(
    order_id: int,
    payload: AfterSalesAnalysisRequest,
    db: DbSession,
    current_user: CurrentUser,
) -> dict:
    """整合订单、退款资格、物流与历史记录，给出售后处理建议。"""
    order = OrderService(db).get_order(order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    return ok(
        AfterSalesService(db).analyze(
            order_id,
            description=payload.description or "",
            refund_reason=payload.refund_reason,
        )
    )
