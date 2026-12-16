"""退款管理接口：refunds 表的列表、资格判断、申请与审批。

核心功能：
1. 退款查询：分页查询退款单列表与退款详情，customer 角色仅能查看本人退款。
2. 退款资格：按订单状态、签收时间与历史退款判断是否可退。
3. 退款申请：创建退款申请前先校验资格并锁定订单。
4. 退款审批：管理员审批通过或驳回退款，并同步更新订单状态。

接口分组：
1. 查询接口：GET /refunds、GET /refunds/{refund_id}
2. 申请与资格：POST /refunds、POST /refunds/eligibility
3. 审批接口：POST /refunds/{refund_id}/approve、POST /refunds/{refund_id}/reject

核心流程：
1. 列表查询（list_refunds）
客户范围隔离与分页
依赖 CurrentUser，普通客户经 get_customer_id_for_user 强制限定本人，调用 RefundService.list_refunds 分页返回退款单。

2. 资格判断与申请（check_eligibility / create_refund）
订单校验与退款创建
先查询订单并调用 assert_customer_access 校验访问权；eligibility 调用 check_eligibility 判断可退性，create_refund 经 RefundCreator 校验权限后创建申请并锁定订单。

3. 退款详情（get_refund）
单条查询与权限校验
调用 RefundService.get_refund 获取退款单，再按 refund.customer_id 校验当前用户访问权限。

4. 退款审批（approve_refund / reject_refund）
管理员审批
依赖 AdminUser 校验管理员身份，调用 RefundService.approve / reject 处理退款并同步更新订单状态。
"""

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

# 退款申请权限依赖
RefundCreator = Annotated[
    User, Depends(require_permissions("refund:create", "refund:write"))
]
# 退款写入权限依赖
RefundWriter = Annotated[User, Depends(require_permissions("refund:write"))]


# 退款列表接口：支持按状态、客户、订单与关键字过滤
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
    # 普通客户只能查看自己的退款，强制覆盖客户 ID 过滤条件
    own_id = CustomerService(db).get_customer_id_for_user(current_user)
    if own_id is not None:
        customer_id = own_id
    # 校验当前用户是否有权访问该客户的数据
    CustomerService(db).assert_customer_access(current_user, customer_id)
    items, total = RefundService(db).list_refunds(
        page=pagination.page,
        page_size=pagination.page_size,
        status=status_filter,
        customer_id=customer_id,
        order_id=order_id,
        keyword=keyword,
    )
    # 转换为输出结构并组装分页结果
    return ok(
        page_result(
            [RefundOut.model_validate(item) for item in items],
            total,
            pagination.page,
            pagination.page_size,
        )
    )


# 创建退款申请接口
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
    # 校验当前用户是否有权访问该订单所属客户
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    refund = RefundService(db).create_refund(payload, actor=current_user)
    return ok(RefundOut.model_validate(refund))


# 退款资格判断接口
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
    # 校验当前用户是否有权访问该订单所属客户
    CustomerService(db).assert_customer_access(current_user, order.customer_id)
    result = RefundService(db).check_eligibility(
        payload.order_id, reason=payload.reason
    )
    return ok(result)


# 退款详情接口
@router.get("/{refund_id}", response_model=ApiResponse[RefundOut], summary="退款详情")
def get_refund(refund_id: int, db: DbSession, current_user: CurrentUser) -> dict:
    """按 ID 查询退款单。"""
    service = RefundService(db)
    refund = service.get_refund(refund_id)
    # 校验当前用户是否有权访问该退款所属客户
    CustomerService(db).assert_customer_access(current_user, refund.customer_id)
    return ok(RefundOut.model_validate(refund))


# 审批通过退款接口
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


# 驳回退款接口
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
