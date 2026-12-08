"""退款管理接口：refunds 表的列表、资格判断、申请与审批。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.response import ApiResponse, PageData, ok, page_result
from app.database.postgres.models import User
from app.dependencies import (
    AdminUser,
    CurrentUser,
    DbSession,
    Pagination,
    require_permissions,
)
from app.schemas.refund import (
    RefundCreate,
    RefundEligibilityOut,
    RefundEligibilityRequest,
    RefundOut,
    RefundReviewRequest,
    RefundReviewResponse,
)
from app.services.customer_service import CustomerService
from app.services.order_service import OrderService
from app.services.refund_service import RefundService

router = APIRouter(prefix="/refunds", tags=["退款管理"])

RefundCreator = Annotated[
    User, Depends(require_permissions("refund:create", "refund:write"))
]
RefundWriter = Annotated[User, Depends(require_permissions("refund:write"))]


@router.get("", response_model=ApiResponse[PageData[RefundOut]], summary="退款列表")
def list_refunds(
    db: DbSession,
    current_user: CurrentUser,
    pagination: Pagination,
    status_filter: str | None = Query(None, alias="status", description="退款状态"),
    customer_id: int | None = Query(None, description="客户 ID"),
    order_id: int | None = Query(None, description="订单 ID"),
    keyword: str | None = Query(None, description="退款单号/订单号"),
) -> dict:
    """分页查询退款单；customer 角色仅能查看自己的退款。"""
    own_id = CustomerService(db).get_customer_id_for_user(current_user)
    if own_id is not None:
        customer_id = own_id
    CustomerService(db).assert_customer_access(current_user, customer_id)
    items, total = RefundService(db).list_refunds(
        page=pagination.page,
        page_size=pagination.page_size,
        status=status_filter,
        customer_id=customer_id,
        order_id=order_id,
        keyword=keyword,
    )
    return ok(
        page_result(
            [RefundOut.model_validate(item) for item in items],
            total,
            pagination.page,
            pagination.page_size,
        )
    )


@router.post(
    "",
    response_model=ApiResponse[RefundOut],
    status_code=status.HTTP_201_CREATED,
    summary="创建退款申请",
)
def create_refund(
    payload: RefundCreate,
    db: DbSession,
    current_user: CurrentUser,
    _: RefundCreator,
) -> dict:
    """创建退款申请：先校验资格再锁定订单；customer 仅限本人订单。"""
    order = OrderService(db).get_order(payload.order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    refund = RefundService(db).create_refund(payload, actor=current_user)
    return ok(RefundOut.model_validate(refund))


@router.post(
    "/eligibility",
    response_model=ApiResponse[RefundEligibilityOut],
    summary="退款资格判断",
)
def check_eligibility(
    payload: RefundEligibilityRequest, db: DbSession, current_user: CurrentUser
) -> dict:
    """按订单状态、签收时间与历史退款判断是否可退。"""
    order = OrderService(db).get_order(payload.order_id)
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    result = RefundService(db).check_eligibility(
        payload.order_id, reason=payload.reason
    )
    return ok(result)


@router.get("/{refund_id}", response_model=ApiResponse[RefundOut], summary="退款详情")
def get_refund(refund_id: int, db: DbSession, current_user: CurrentUser) -> dict:
    """按 ID 查询退款单。"""
    service = RefundService(db)
    refund = service.get_refund(refund_id)
    CustomerService(db).assert_customer_access(current_user, refund.customer_id)
    return ok(RefundOut.model_validate(refund))


@router.post(
    "/{refund_id}/approve",
    response_model=ApiResponse[RefundReviewResponse],
    summary="审批通过退款",
)
def approve_refund(
    refund_id: int,
    db: DbSession,
    admin: AdminUser,
    payload: RefundReviewRequest | None = None,
) -> dict:
    """管理员审批通过退款并更新订单状态。"""
    result = RefundService(db).approve(refund_id, admin.id, payload)
    return ok(result)


@router.post(
    "/{refund_id}/reject",
    response_model=ApiResponse[RefundReviewResponse],
    summary="驳回退款",
)
def reject_refund(
    refund_id: int,
    db: DbSession,
    admin: AdminUser,
    payload: RefundReviewRequest | None = None,
) -> dict:
    """管理员驳回退款并恢复订单状态。"""
    result = RefundService(db).reject(refund_id, admin.id, payload)
    return ok(result)
