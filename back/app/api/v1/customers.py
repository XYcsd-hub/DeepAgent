"""客户管理接口：客户资料、会员信息、客户订单与历史记录。

客户主档对应 customers，会员信息对应 customer_memberships。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.constants import Roles
from app.core.response import ApiResponse, PageData, ok, page_result
from app.database.postgres.models import User
from app.dependencies import CurrentUser, DbSession, Pagination, require_permissions, user_roles
from app.schemas.common import MessageResponse
from app.schemas.customer import (
    CustomerCreate,
    CustomerHistoryOut,
    CustomerOut,
    CustomerUpdate,
)
from app.schemas.order import OrderOut
from app.services.customer_service import CustomerService

router = APIRouter(prefix="/customers", tags=["客户管理"])

CustomerWriter = Annotated[User, Depends(require_permissions("customer:write"))]


def _list_account_user_id(user: User) -> int | None:
    """普通客户只能查看自己的档案；staff 角色不受限。"""
    roles = set(user_roles(user))
    if roles & set(Roles.STAFF):
        return None
    if Roles.CUSTOMER in roles:
        return user.id
    return None


@router.get("", response_model=ApiResponse[PageData[CustomerOut]], summary="客户列表")
def list_customers(
    db: DbSession,
    current_user: CurrentUser,
    pagination: Pagination,
    keyword: str | None = Query(None, description="姓名/手机号/客户编号/邮箱关键字"),
    membership_level: str | None = Query(None, description="会员等级"),
    member_level: str | None = Query(
        None, include_in_schema=False, description="兼容旧参数"
    ),
) -> dict:
    """分页查询客户；customer 角色仅能查看自己的客户档案。"""
    service = CustomerService(db)
    items, total = service.list_customers(
        page=pagination.page,
        page_size=pagination.page_size,
        keyword=keyword,
        membership_level=membership_level or member_level,
        account_user_id=_list_account_user_id(current_user),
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
    response_model=ApiResponse[CustomerOut],
    status_code=status.HTTP_201_CREATED,
    summary="创建客户",
)
def create_customer(payload: CustomerCreate, db: DbSession, staff: CustomerWriter) -> dict:
    """创建客户档案，编号为空时自动生成；可同时创建会员信息。"""
    service = CustomerService(db)
    customer = service.create_customer(payload)
    return ok(service.to_out(customer))


@router.get("/{customer_id}", response_model=ApiResponse[CustomerOut], summary="客户详情")
def get_customer(
    customer_id: int, db: DbSession, current_user: CurrentUser
) -> dict:
    """按 ID 查询客户；customer 角色仅能访问自己。"""
    service = CustomerService(db)
    service.assert_customer_access(current_user, customer_id)
    customer = service.get_customer(customer_id)
    return ok(service.to_out(customer))


@router.put("/{customer_id}", response_model=ApiResponse[CustomerOut], summary="更新客户")
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    db: DbSession,
    staff: CustomerWriter,
) -> dict:
    """更新客户资料与会员信息。"""
    service = CustomerService(db)
    customer = service.update_customer(customer_id, payload)
    return ok(service.to_out(customer))


@router.delete(
    "/{customer_id}", response_model=ApiResponse[MessageResponse], summary="删除客户"
)
def delete_customer(customer_id: int, db: DbSession, staff: CustomerWriter) -> dict:
    """删除客户档案。"""
    CustomerService(db).delete_customer(customer_id)
    return ok(MessageResponse(message="客户已删除"))


@router.get(
    "/{customer_id}/orders",
    response_model=ApiResponse[PageData[OrderOut]],
    summary="客户订单",
)
def get_customer_orders(
    customer_id: int,
    db: DbSession,
    current_user: CurrentUser,
    pagination: Pagination,
) -> dict:
    """查询客户名下订单（分页）。"""
    service = CustomerService(db)
    service.assert_customer_access(current_user, customer_id)
    items, total = service.get_customer_orders(
        customer_id, page=pagination.page, page_size=pagination.page_size
    )
    return ok(
        page_result(
            [OrderOut.model_validate(item) for item in items],
            total,
            pagination.page,
            pagination.page_size,
        )
    )


@router.get(
    "/{customer_id}/history",
    response_model=ApiResponse[CustomerHistoryOut],
    summary="客户历史记录",
)
def get_customer_history(
    customer_id: int,
    db: DbSession,
    current_user: CurrentUser,
    limit: int = Query(5, ge=1, le=50, description="每类记录条数"),
) -> dict:
    """聚合客户最近订单、工单、退款与投诉。"""
    service = CustomerService(db)
    service.assert_customer_access(current_user, customer_id)
    history = service.get_history(customer_id, limit=limit)
    return ok(history)
