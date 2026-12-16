"""客户管理接口模块：提供客户资料、会员信息、客户订单与历史记录查询。

实现了四个核心功能：
1. 客户档案管理：分页查询、创建、详情、更新与删除客户档案，支持会员信息联动。
2. 数据权限隔离：普通客户只能查看自己的档案、订单与历史，员工角色不受限。
3. 客户订单查询：分页返回客户名下订单。
4. 客户历史聚合：汇总客户最近的订单、工单、退款与投诉记录。

接口分组：
1. 档案接口：GET/POST /customers、GET/PUT/DELETE /customers/{customer_id}
2. 关联接口：GET /customers/{customer_id}/orders、GET /customers/{customer_id}/history

客户主档对应 customers，会员信息对应 customer_memberships。

核心流程：
1. 数据权限判定（_list_account_user_id）
列表范围限制
根据当前用户角色返回账号用户 ID：staff 不受限返回 None，customer 返回本人 user.id 以限制列表范围。

2. 列表查询（list_customers）
分页档案查询
依赖 CurrentUser 与 Pagination，结合 _list_account_user_id 调用 CustomerService.list_customers 并转为输出结构分页返回。

3. 档案维护（create_customer / update_customer / delete_customer）
客户与会员信息写入
通过 CustomerWriter 依赖校验 customer:write 权限，调用 CustomerService 对应方法创建、更新（含会员联动）或删除客户档案。

4. 详情与关联查询（get_customer / get_customer_orders / get_customer_history）
访问校验与关联数据读取
先调用 assert_customer_access 校验访问权限，再查询客户详情、名下订单分页列表或聚合历史记录。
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

# 客户写权限依赖别名
CustomerWriter = Annotated[User, Depends(require_permissions("customer:write"))]


# 解析列表查询应限制的账号用户 ID：普通客户返回本人 ID，员工返回 None（不限制）
def _list_account_user_id(user: User) -> int | None:
    """普通客户只能查看自己的档案；staff 角色不受限。"""
    roles = set(user_roles(user))
    if roles & set(Roles.STAFF):
        return None
    if Roles.CUSTOMER in roles:
        return user.id
    return None


# 客户列表接口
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


# 创建客户接口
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


# 客户详情接口
@router.get("/{customer_id}", response_model=ApiResponse[CustomerOut], summary="客户详情")
def get_customer(
    customer_id: int, db: DbSession, current_user: CurrentUser
) -> dict:
    """按 ID 查询客户；customer 角色仅能访问自己。"""
    service = CustomerService(db)
    service.assert_customer_access(current_user, customer_id)
    customer = service.get_customer(customer_id)
    return ok(service.to_out(customer))


# 更新客户接口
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


# 删除客户接口
@router.delete(
    "/{customer_id}", response_model=ApiResponse[MessageResponse], summary="删除客户"
)
def delete_customer(customer_id: int, db: DbSession, staff: CustomerWriter) -> dict:
    """删除客户档案。"""
    CustomerService(db).delete_customer(customer_id)
    return ok(MessageResponse(message="客户已删除"))


# 客户订单列表接口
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


# 客户历史记录聚合接口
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
