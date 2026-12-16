"""工单管理接口：tickets / ticket_assignments / ticket_logs。

核心功能：
1. 工单查询：分页查询工单列表、按 ID 查看详情，customer 角色仅能查看自己的工单。
2. 工单维护：创建、更新、分配、状态流转与关闭工单。
3. 升级与分类：升级工单优先级、按标题/描述重新做规则分类。
4. 处理日志：查询工单处理日志并追加上报记录。
5. 统计概览：返回各状态/优先级数量、今日新增与平均处理时长。

接口分组：
1. 工单接口：GET/POST /tickets、GET/PUT /tickets/{ticket_id}
2. 操作接口：POST /tickets/{ticket_id}/assign、/status、/close、/escalate、/classify
3. 日志与统计：GET/POST /tickets/{ticket_id}/logs、GET /tickets/stats/overview

核心流程：
1. 列表查询（list_tickets）
多条件过滤与客户隔离
依赖 CurrentUser，普通客户经 get_customer_id_for_user 强制限定本人并校验访问权，调用 TicketService.list_tickets 分页返回。

2. 创建与更新（create_ticket / update_ticket）
工单维护
create_ticket 经 TicketCreator 校验权限，按订单或客户校验访问权后创建并自动生成编号与优先级；update_ticket 经 TicketWriter 校验后修改工单。

3. 工单操作（assign_ticket / change_ticket_status / close_ticket / escalate_ticket / classify_ticket）
分配、流转、关闭与升级
分别经 TicketAssigner / TicketWriter 权限依赖校验，调用 TicketService 对应方法完成分配、合法状态流转、关闭、升级（优先级至少 high）与规则重分类。

4. 详情、日志与统计（get_ticket / get_ticket_logs / add_ticket_log / ticket_stats）
访问校验与记录查询
详情、日志与追加记录先校验工单所属客户访问权限；ticket_logs 返回时间正序日志，add_ticket_log 追加不改变状态的记录，ticket_stats 返回统计概览。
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

# 工单读取权限依赖
TicketReader = Annotated[User, Depends(require_permissions("ticket:read"))]
# 工单创建权限依赖
TicketCreator = Annotated[User, Depends(require_permissions("ticket:create"))]
# 工单写入权限依赖
TicketWriter = Annotated[User, Depends(require_permissions("ticket:write"))]
# 工单分配权限依赖
TicketAssigner = Annotated[User, Depends(require_permissions("ticket:assign"))]


# 工单列表接口：支持按状态、优先级、类型、受理人、客户与关键字过滤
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
    # 普通客户只能查看自己的工单，强制覆盖客户 ID 过滤条件
    own_id = CustomerService(db).get_customer_id_for_user(current_user)
    if own_id is not None:
        customer_id = own_id
    # 校验当前用户是否有权访问该客户的数据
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
    # 转换为输出结构并组装分页结果
    return ok(
        page_result(
            [TicketOut.model_validate(item) for item in items],
            total,
            pagination.page,
            pagination.page_size,
        )
    )


# 创建工单接口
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
    # 指定订单时校验订单所属客户访问权限，否则按客户 ID 校验
    if payload.order_id is not None:
        order = OrderService(db).get_order(payload.order_id)
        CustomerService(db).assert_customer_access(current_user, order.customer_id)
    elif payload.customer_id is not None:
        CustomerService(db).assert_customer_access(current_user, payload.customer_id)
    ticket = TicketService(db).create_ticket(payload, creator_id=staff.id)
    return ok(TicketOut.model_validate(ticket))


# 工单统计概览接口
@router.get(
    "/stats/overview",
    response_model=ApiResponse[TicketStatsOut],
    summary="工单统计概览",
)
def ticket_stats(db: DbSession, staff: TicketReader) -> dict:
    """返回各状态/优先级数量、今日新增与平均处理时长。"""
    return ok(TicketService(db).stats_overview())


# 工单处理日志列表接口
@router.get(
    "/{ticket_id}/logs",
    response_model=ApiResponse[list[TicketLogOut]],
    summary="工单处理日志",
)
def get_ticket_logs(ticket_id: int, db: DbSession, staff: TicketReader) -> dict:
    """按时间正序返回工单处理日志。"""
    ticket = TicketService(db).get_ticket(ticket_id)
    # 校验当前用户是否有权访问该工单所属客户
    CustomerService(db).assert_customer_access(staff, ticket.customer_id)
    logs = TicketService(db).get_logs(ticket_id)
    return ok([TicketLogOut.model_validate(log) for log in logs])


# 追加工单处理记录接口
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
    # 校验当前用户是否有权访问该工单所属客户
    CustomerService(db).assert_customer_access(staff, ticket.customer_id)
    log = TicketService(db).add_log(ticket_id, payload, operator_id=staff.id)
    return ok(TicketLogOut.model_validate(log))


# 升级工单接口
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
    # 校验当前用户是否有权访问该工单所属客户
    CustomerService(db).assert_customer_access(staff, ticket.customer_id)
    updated = TicketService(db).escalate(ticket_id, payload, operator_id=staff.id)
    return ok(TicketOut.model_validate(updated))


# 重新分类工单接口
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
    # 校验当前用户是否有权访问该工单所属客户
    CustomerService(db).assert_customer_access(staff, ticket.customer_id)
    return ok(TicketService(db).classify(ticket_id, operator_id=staff.id))


# 工单详情接口
@router.get("/{ticket_id}", response_model=ApiResponse[TicketOut], summary="工单详情")
def get_ticket(ticket_id: int, db: DbSession, current_user: CurrentUser) -> dict:
    """按 ID 查询工单。"""
    ticket = TicketService(db).get_ticket(ticket_id)
    # 校验当前用户是否有权访问该工单所属客户
    CustomerService(db).assert_customer_access(current_user, ticket.customer_id)
    return ok(TicketOut.model_validate(ticket))


# 更新工单接口
@router.put("/{ticket_id}", response_model=ApiResponse[TicketOut], summary="更新工单")
def update_ticket(
    ticket_id: int, payload: TicketUpdate, db: DbSession, staff: TicketWriter
) -> dict:
    """更新工单；已关闭工单不可修改。"""
    ticket = TicketService(db).update_ticket(
        ticket_id, payload, operator_id=staff.id
    )
    return ok(TicketOut.model_validate(ticket))


# 分配工单接口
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
    # 组装操作结果摘要返回
    return ok(
        TicketActionResponse(
            ticket_id=ticket.id,
            ticket_no=ticket.ticket_no,
            status=ticket.status,
            assignee_id=ticket.assignee_id,
            message="工单已分配",
        )
    )


# 工单状态流转接口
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
    # 组装操作结果摘要返回
    return ok(
        TicketActionResponse(
            ticket_id=ticket.id,
            ticket_no=ticket.ticket_no,
            status=ticket.status,
            assignee_id=ticket.assignee_id,
            message="工单状态已更新",
        )
    )


# 关闭工单接口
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
    # 组装操作结果摘要返回
    return ok(
        TicketActionResponse(
            ticket_id=ticket.id,
            ticket_no=ticket.ticket_no,
            status=ticket.status,
            assignee_id=ticket.assignee_id,
            message="工单已关闭",
        )
    )
