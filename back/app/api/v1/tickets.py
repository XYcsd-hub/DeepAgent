"""工单管理接口：tickets / ticket_assignments / ticket_logs。"""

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
from app.schemas.ticket import (
    TicketActionResponse,
    TicketAssignRequest,
    TicketClassifyResponse,
    TicketCloseRequest,
    TicketCreate,
    TicketEscalateRequest,
    TicketLogCreate,
    TicketLogOut,
    TicketOut,
    TicketStatsOut,
    TicketStatusRequest,
    TicketUpdate,
)
from app.services.customer_service import CustomerService
from app.services.order_service import OrderService
from app.services.ticket_service import TicketService

router = APIRouter(prefix="/tickets", tags=["工单管理"])

TicketReader = Annotated[User, Depends(require_permissions("ticket:read"))]
TicketCreator = Annotated[User, Depends(require_permissions("ticket:create"))]
TicketWriter = Annotated[User, Depends(require_permissions("ticket:write"))]
TicketAssigner = Annotated[User, Depends(require_permissions("ticket:assign"))]


@router.get("", response_model=ApiResponse[PageData[TicketOut]], summary="工单列表")
def list_tickets(
    db: DbSession,
    current_user: CurrentUser,
    pagination: Pagination,
    status_filter: str | None = Query(None, alias="status", description="工单状态"),
    priority: str | None = Query(None, description="优先级"),
    ticket_type: str | None = Query(None, description="工单类型"),
    assignee_id: int | None = Query(None, description="受理人 ID"),
    customer_id: int | None = Query(None, description="客户 ID"),
    keyword: str | None = Query(None, description="工单号/标题/描述"),
) -> dict:
    """分页查询工单；customer 角色仅能查看自己的工单。"""
    own_id = CustomerService(db).get_customer_id_for_user(current_user)
    if own_id is not None:
        customer_id = own_id
    CustomerService(db).assert_customer_access(current_user, customer_id)
    items, total = TicketService(db).list_tickets(
        page=pagination.page,
        page_size=pagination.page_size,
        status=status_filter,
        priority=priority,
        ticket_type=ticket_type,
        assignee_id=assignee_id,
        customer_id=customer_id,
        keyword=keyword,
    )
    return ok(
        page_result(
            [TicketOut.model_validate(item) for item in items],
            total,
            pagination.page,
            pagination.page_size,
        )
    )


@router.post(
    "",
    response_model=ApiResponse[TicketOut],
    status_code=status.HTTP_201_CREATED,
    summary="创建工单",
)
def create_ticket(
    payload: TicketCreate,
    db: DbSession,
    current_user: CurrentUser,
    staff: TicketCreator,
) -> dict:
    """创建工单，自动生成编号与优先级；支持投诉/会话来源。"""
    if payload.order_id is not None:
        order = OrderService(db).get_order(payload.order_id)
        CustomerService(db).assert_customer_access(current_user, order.customer_id)
    elif payload.customer_id is not None:
        CustomerService(db).assert_customer_access(current_user, payload.customer_id)
    ticket = TicketService(db).create_ticket(payload, creator_id=staff.id)
    return ok(TicketOut.model_validate(ticket))


@router.get(
    "/stats/overview",
    response_model=ApiResponse[TicketStatsOut],
    summary="工单统计概览",
)
def ticket_stats(db: DbSession, staff: TicketReader) -> dict:
    """返回各状态/优先级数量、今日新增与平均处理时长。"""
    return ok(TicketService(db).stats_overview())


@router.get(
    "/{ticket_id}/logs",
    response_model=ApiResponse[list[TicketLogOut]],
    summary="工单处理日志",
)
def get_ticket_logs(ticket_id: int, db: DbSession, staff: TicketReader) -> dict:
    """按时间正序返回工单处理日志。"""
    ticket = TicketService(db).get_ticket(ticket_id)
    CustomerService(db).assert_customer_access(staff, ticket.customer_id)
    logs = TicketService(db).get_logs(ticket_id)
    return ok([TicketLogOut.model_validate(log) for log in logs])


@router.post(
    "/{ticket_id}/logs",
    response_model=ApiResponse[TicketLogOut],
    status_code=status.HTTP_201_CREATED,
    summary="追加工单处理记录",
)
def add_ticket_log(
    ticket_id: int,
    payload: TicketLogCreate,
    db: DbSession,
    staff: TicketWriter,
) -> dict:
    """追加一条处理记录（如联系承运商），不改变工单状态。"""
    ticket = TicketService(db).get_ticket(ticket_id)
    CustomerService(db).assert_customer_access(staff, ticket.customer_id)
    log = TicketService(db).add_log(ticket_id, payload, operator_id=staff.id)
    return ok(TicketLogOut.model_validate(log))


@router.post(
    "/{ticket_id}/escalate",
    response_model=ApiResponse[TicketOut],
    summary="升级工单",
)
def escalate_ticket(
    ticket_id: int,
    payload: TicketEscalateRequest,
    db: DbSession,
    staff: TicketWriter,
) -> dict:
    """升级工单到 escalated，优先级至少为 high，可同时转交受理人。"""
    ticket = TicketService(db).get_ticket(ticket_id)
    CustomerService(db).assert_customer_access(staff, ticket.customer_id)
    updated = TicketService(db).escalate(ticket_id, payload, operator_id=staff.id)
    return ok(TicketOut.model_validate(updated))


@router.post(
    "/{ticket_id}/classify",
    response_model=ApiResponse[TicketClassifyResponse],
    summary="重新分类工单",
)
def classify_ticket(
    ticket_id: int,
    db: DbSession,
    staff: TicketWriter,
) -> dict:
    """按标题/描述重新做规则分类，结果变化时同步工单并写日志。"""
    ticket = TicketService(db).get_ticket(ticket_id)
    CustomerService(db).assert_customer_access(staff, ticket.customer_id)
    return ok(TicketService(db).classify(ticket_id, operator_id=staff.id))


@router.get("/{ticket_id}", response_model=ApiResponse[TicketOut], summary="工单详情")
def get_ticket(ticket_id: int, db: DbSession, current_user: CurrentUser) -> dict:
    """按 ID 查询工单。"""
    ticket = TicketService(db).get_ticket(ticket_id)
    CustomerService(db).assert_customer_access(current_user, ticket.customer_id)
    return ok(TicketOut.model_validate(ticket))


@router.put("/{ticket_id}", response_model=ApiResponse[TicketOut], summary="更新工单")
def update_ticket(
    ticket_id: int, payload: TicketUpdate, db: DbSession, staff: TicketWriter
) -> dict:
    """更新工单；已关闭工单不可修改。"""
    ticket = TicketService(db).update_ticket(
        ticket_id, payload, operator_id=staff.id
    )
    return ok(TicketOut.model_validate(ticket))


@router.post(
    "/{ticket_id}/assign",
    response_model=ApiResponse[TicketActionResponse],
    summary="分配工单",
)
def assign_ticket(
    ticket_id: int, payload: TicketAssignRequest, db: DbSession, staff: TicketAssigner
) -> dict:
    """将工单分配给管理员/客服，并记录分配历史。"""
    ticket = TicketService(db).assign(ticket_id, payload, operator_id=staff.id)
    return ok(
        TicketActionResponse(
            ticket_id=ticket.id,
            ticket_no=ticket.ticket_no,
            status=ticket.status,
            assignee_id=ticket.assignee_id,
            message="工单已分配",
        )
    )


@router.post(
    "/{ticket_id}/status",
    response_model=ApiResponse[TicketActionResponse],
    summary="工单状态流转",
)
def change_ticket_status(
    ticket_id: int,
    payload: TicketStatusRequest,
    db: DbSession,
    staff: TicketWriter,
) -> dict:
    """按合法流转规则变更工单状态，并写入处理日志。"""
    ticket = TicketService(db).change_status(
        ticket_id, payload, operator_id=staff.id
    )
    return ok(
        TicketActionResponse(
            ticket_id=ticket.id,
            ticket_no=ticket.ticket_no,
            status=ticket.status,
            assignee_id=ticket.assignee_id,
            message="工单状态已更新",
        )
    )


@router.post(
    "/{ticket_id}/close",
    response_model=ApiResponse[TicketActionResponse],
    summary="关闭工单",
)
def close_ticket(
    ticket_id: int,
    db: DbSession,
    staff: TicketWriter,
    payload: TicketCloseRequest | None = None,
) -> dict:
    """关闭工单；已关闭工单不可再次关闭或修改。"""
    ticket = TicketService(db).close_ticket(
        ticket_id, payload, operator_id=staff.id
    )
    return ok(
        TicketActionResponse(
            ticket_id=ticket.id,
            ticket_no=ticket.ticket_no,
            status=ticket.status,
            assignee_id=ticket.assignee_id,
            message="工单已关闭",
        )
    )
