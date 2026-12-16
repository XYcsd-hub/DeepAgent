"""工单服务：tickets / ticket_assignments / ticket_logs。

严格使用 24 表结构：
- 工单主表 tickets；
- 分配/转派记录 ticket_assignments；
- 状态与处理日志 ticket_logs；
- 不再使用 category/creator_id/tags/sla_due_at 等旧字段。

核心功能：
1. 工单查询：分页筛选、按 ID/工单号查询，读取处理日志与分配记录。
2. 工单创建：支持手工、投诉、会话三种来源，自动规则分类并校验客户/订单归属。
3. 工单流转：更新、分配、状态变更、关闭、升级与追加日志，均写入操作记录。
4. 工单统计：按状态/优先级汇总数量，统计今日新增与平均处理时长。

核心流程：
1. 工单查询（TicketService.list_tickets / get_ticket / get_ticket_by_no / get_logs / get_assignments）
读取工单及处理记录
按状态、优先级、类型、处理人、客户、登录用户与关键字过滤工单，并读取指定工单的处理日志与分配记录。

2. 工单创建（TicketService.create_ticket / classify_ticket）
校验后建单
支持 manual/complaint/chat 来源，从投诉或会话带出默认字段，校验客户与订单归属，调用 classify_ticket 推断类型与优先级，写入 tickets、分配记录与创建日志并回写投诉 ticket_id。

3. 工单流转（TicketService.update_ticket / assign / change_status / close_ticket / escalate / add_log）
执行状态与分配变更
更新字段或经 _apply_status 按 _ALLOWED_TRANSITIONS 校验状态流转，分配工单写入 ticket_assignments，关闭、升级与追加日志均记录 TicketLog。

4. 规则重分类（TicketService.classify）
刷新分类与优先级
重新调用 classify_ticket 分类，类型或优先级变化时更新工单并写入 classify 日志，返回置信度与命中关键词。

5. 工单统计（TicketService.stats_overview）
汇总工单指标
按状态与优先级聚合数量，统计今日新增、未关闭数量、已关闭数量以及已解决工单的平均处理时长。
"""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timezone
from typing import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.constants import TicketPriority, TicketStatus
from app.core.exceptions import BusinessError, ConflictError, NotFoundError
from app.database.postgres.models import (
    Complaint,
    Customer,
    Order,
    Ticket,
    TicketAssignment,
    TicketLog,
)
from app.database.postgres.repositories.base import BaseRepository
from app.schemas.ticket import (
    TicketAssignRequest,
    TicketClassifyResponse,
    TicketCloseRequest,
    TicketCreate,
    TicketEscalateRequest,
    TicketLogCreate,
    TicketLogOut,
    TicketStatsOut,
    TicketStatusRequest,
    TicketUpdate,
)
from app.services.ticket_classifier import classify_ticket
from app.services.user_service import UserService

# 投诉严重程度到工单优先级的映射
_SEVERITY_PRIORITY = {
    "urgent": TicketPriority.URGENT,
    "high": TicketPriority.HIGH,
    "normal": TicketPriority.NORMAL,
    "low": TicketPriority.LOW,
}

# 允许的工单来源集合
_VALID_SOURCES = ("manual", "complaint", "chat")

# 工单状态流转规则：当前状态 -> 允许流转到的目标状态集合
_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    TicketStatus.OPEN: {
        TicketStatus.ASSIGNED,
        TicketStatus.IN_PROGRESS,
        TicketStatus.PENDING_CUSTOMER,
        TicketStatus.ESCALATED,
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED,
    },
    TicketStatus.ASSIGNED: {
        TicketStatus.OPEN,
        TicketStatus.IN_PROGRESS,
        TicketStatus.PENDING_CUSTOMER,
        TicketStatus.ESCALATED,
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED,
    },
    TicketStatus.IN_PROGRESS: {
        TicketStatus.PENDING_CUSTOMER,
        TicketStatus.ESCALATED,
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED,
    },
    TicketStatus.PENDING_CUSTOMER: {
        TicketStatus.IN_PROGRESS,
        TicketStatus.ESCALATED,
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED,
    },
    TicketStatus.ESCALATED: {
        TicketStatus.ASSIGNED,
        TicketStatus.IN_PROGRESS,
        TicketStatus.PENDING_CUSTOMER,
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED,
    },
    TicketStatus.RESOLVED: {
        TicketStatus.IN_PROGRESS,
        TicketStatus.CLOSED,
    },
    TicketStatus.CLOSED: set(),
}


# 工单数据访问仓库
class TicketRepository(BaseRepository[Ticket]):
    """工单数据访问。"""

    model = Ticket


# 工单业务服务
class TicketService:
    """工单业务逻辑。"""

    # 初始化工单服务，保存数据库会话与仓库
    def __init__(self, db: Session) -> None:
        """初始化工单服务。"""
        self.db = db
        self.repo = TicketRepository(db)

    # ------------------------------------------------------------------ 查询
    # 分页查询工单列表
    def list_tickets(
        self,
        *,
        page: int = 1,
        page_size: int = 10,
        status: str | None = None,
        priority: str | None = None,
        ticket_type: str | None = None,
        assignee_id: int | None = None,
        customer_id: int | None = None,
        user_id: int | None = None,
        keyword: str | None = None,
    ) -> tuple[Sequence[Ticket], int]:
        """分页查询工单。"""
        conditions = []
        stmt = select(Ticket)
        count_stmt = select(func.count(Ticket.id))

        if status:
            conditions.append(Ticket.status == status)
        if priority:
            conditions.append(Ticket.priority == priority)
        if ticket_type:
            conditions.append(Ticket.ticket_type == ticket_type)
        if assignee_id is not None:
            conditions.append(Ticket.assignee_id == assignee_id)
        if customer_id is not None:
            conditions.append(Ticket.customer_id == customer_id)
        # 按登录用户过滤时需关联客户表
        if user_id is not None:
            stmt = stmt.join(Customer, Customer.id == Ticket.customer_id)
            count_stmt = count_stmt.join(Customer, Customer.id == Ticket.customer_id)
            conditions.append(Customer.account_user_id == user_id)
        # 关键字匹配工单号、标题或描述
        if keyword:
            pattern = f"%{keyword.strip()}%"
            conditions.append(
                or_(
                    Ticket.ticket_no.ilike(pattern),
                    Ticket.title.ilike(pattern),
                    Ticket.description.ilike(pattern),
                )
            )

        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)
        total = self.db.execute(count_stmt).scalar_one()
        stmt = (
            stmt.order_by(Ticket.id.desc())
            .offset((max(page, 1) - 1) * page_size)
            .limit(page_size)
        )
        return self.db.execute(stmt).scalars().all(), total

    # 按 ID 获取工单，不存在时抛出 404
    def get_ticket(self, ticket_id: int) -> Ticket:
        """按 ID 获取工单。"""
        return self.repo.get_or_404(ticket_id, f"工单不存在: {ticket_id}")

    # 按工单号获取工单
    def get_ticket_by_no(self, ticket_no: str) -> Ticket:
        """按工单号获取工单，供工具复用。"""
        ticket = self.db.execute(
            select(Ticket).where(Ticket.ticket_no == str(ticket_no))
        ).scalar_one_or_none()
        if ticket is None:
            raise NotFoundError(f"工单不存在: {ticket_no}")
        return ticket

    # 查询工单处理日志
    def get_logs(self, ticket_id: int) -> list[TicketLog]:
        """按时间正序返回工单处理日志。"""
        return list(
            self.db.execute(
                select(TicketLog)
                .where(TicketLog.ticket_id == ticket_id)
                .order_by(TicketLog.created_at, TicketLog.id)
            )
            .scalars()
            .all()
        )

    # 查询工单分配记录
    def get_assignments(self, ticket_id: int) -> list[TicketAssignment]:
        """按时间正序返回工单分配记录。"""
        return list(
            self.db.execute(
                select(TicketAssignment)
                .where(TicketAssignment.ticket_id == ticket_id)
                .order_by(TicketAssignment.created_at, TicketAssignment.id)
            )
            .scalars()
            .all()
        )

    # ------------------------------------------------------------------ 创建
    # 创建工单
    def create_ticket(self, payload: TicketCreate, creator_id: int | None = None) -> Ticket:
        """创建工单，自动生成编号；支持从投诉或会话创建。"""
        source = (payload.source or "manual").strip()
        if source not in _VALID_SOURCES:
            raise BusinessError(f"工单来源不合法，可选: {', '.join(_VALID_SOURCES)}")

        customer_id = payload.customer_id
        order_id = payload.order_id
        conversation_id = payload.conversation_id
        ticket_type = payload.ticket_type or "other"
        title = payload.title
        description = payload.description
        severity: str | None = None
        complaint: Complaint | None = None

        # 从投诉创建时自动带出客户、订单、类型与描述
        if payload.complaint_id is not None:
            complaint = self.db.get(Complaint, payload.complaint_id)
            if complaint is None:
                raise NotFoundError(f"投诉不存在: {payload.complaint_id}")
            source = "complaint"
            customer_id = customer_id or complaint.customer_id
            order_id = order_id or complaint.order_id
            ticket_type = complaint.complaint_type or ticket_type
            description = description or complaint.complaint_content
            title = title or f"投诉工单：{(complaint.complaint_content or '')[:40]}"
            severity = complaint.severity

        # 从会话创建时补默认标题与描述
        if conversation_id is not None:
            source = "chat"
            title = title or f"会话工单：{conversation_id}"
            description = description or f"由客服会话 {conversation_id} 创建的工单"

        title = (title or "").strip()
        description = (description or "").strip()
        if not title:
            raise BusinessError("工单标题不能为空")
        if not description:
            raise BusinessError("工单描述不能为空")

        # 校验客户与订单存在且归属一致
        if customer_id is not None and self.db.get(Customer, customer_id) is None:
            raise NotFoundError(f"客户不存在: {customer_id}")
        if order_id is not None:
            order = self.db.get(Order, order_id)
            if order is None:
                raise NotFoundError(f"订单不存在: {order_id}")
            if customer_id is not None and order.customer_id != customer_id:
                raise BusinessError("订单不属于该客户")
            customer_id = customer_id or order.customer_id
        if customer_id is None:
            raise BusinessError("工单必须关联客户")

        # 未显式指定类型时按标题/描述做规则分类；分类结果可提升优先级。
        classified = classify_ticket(title, description, ticket_type)
        ticket_type = classified["ticket_type"]

        # 优先使用显式优先级，其次按投诉严重程度映射，最后参考分类结果
        priority = payload.priority or _SEVERITY_PRIORITY.get(
            severity or "", TicketPriority.NORMAL
        )
        if (
            payload.priority is None
            and severity is None
            and classified["priority"] != TicketPriority.NORMAL
        ):
            priority = classified["priority"]
        if priority not in TicketPriority.ALL:
            raise BusinessError(f"优先级不合法: {priority}")

        # 指定处理人时校验其可分配
        assignee_id = payload.assignee_id
        if assignee_id is not None:
            UserService(self.db).require_assignable(assignee_id)

        # 有处理人时默认进入已分配状态
        status = payload.status or TicketStatus.OPEN
        if assignee_id is not None and status == TicketStatus.OPEN:
            status = TicketStatus.ASSIGNED

        ticket = Ticket(
            ticket_no=self._generate_ticket_no(),
            ticket_type=ticket_type,
            title=title,
            description=description,
            priority=priority,
            status=status,
            source=source,
            customer_id=customer_id,
            order_id=order_id,
            conversation_id=conversation_id,
            assignee_id=assignee_id,
            created_by=creator_id,
        )
        self.db.add(ticket)
        self.db.flush()

        # 创建时指定了处理人则记录一条分配记录
        if assignee_id is not None:
            self.db.add(
                TicketAssignment(
                    ticket_id=ticket.id,
                    assigned_to=assignee_id,
                    assigned_by=creator_id,
                    assign_reason="创建工单时分配",
                )
            )
        # 写入创建日志
        self.db.add(
            TicketLog(
                ticket_id=ticket.id,
                operator_id=creator_id,
                operation_type="create",
                new_status=status,
                operation_content="创建工单",
            )
        )
        # 回写投诉上的关联工单 ID
        if complaint is not None:
            complaint.ticket_id = ticket.id
        self.db.commit()
        self.db.refresh(ticket)
        return ticket

    # ------------------------------------------------------------------ 更新
    # 更新工单信息
    def update_ticket(
        self,
        ticket_id: int,
        payload: TicketUpdate,
        operator_id: int | None = None,
    ) -> Ticket:
        """更新工单；已关闭工单不可修改。"""
        ticket = self.get_ticket(ticket_id)
        if ticket.status == TicketStatus.CLOSED:
            raise BusinessError("工单已关闭，不可修改")

        data = payload.model_dump(exclude_unset=True)
        # 变更处理人前校验其可分配
        if data.get("assignee_id") is not None:
            UserService(self.db).require_assignable(data["assignee_id"])

        # 状态变更走统一的流转校验逻辑，其余字段直接更新
        target_status = data.pop("status", None)
        for key, value in data.items():
            if hasattr(ticket, key):
                setattr(ticket, key, value)
        if target_status is not None:
            self._apply_status(ticket, target_status, operator_id=operator_id)
        else:
            self.db.add(
                TicketLog(
                    ticket_id=ticket.id,
                    operator_id=operator_id,
                    operation_type="update",
                    old_status=ticket.status,
                    new_status=ticket.status,
                    operation_content="更新工单",
                )
            )
        self.db.commit()
        self.db.refresh(ticket)
        return ticket

    # 分配工单
    def assign(
        self,
        ticket_id: int,
        payload: TicketAssignRequest,
        operator_id: int | None = None,
    ) -> Ticket:
        """分配工单给管理员/客服，并写入 ticket_assignments。"""
        ticket = self.get_ticket(ticket_id)
        if ticket.status == TicketStatus.CLOSED:
            raise BusinessError("工单已关闭，不可分配")
        if ticket.status == TicketStatus.RESOLVED:
            raise BusinessError("工单已解决，请先重新打开再分配")

        UserService(self.db).require_assignable(payload.assignee_id)
        previous_assignee = ticket.assignee_id
        previous_status = ticket.status
        ticket.assignee_id = payload.assignee_id
        # 待处理/已分配/待客户回复状态分配后统一为已分配
        if ticket.status in (
            TicketStatus.OPEN,
            TicketStatus.ASSIGNED,
            TicketStatus.PENDING_CUSTOMER,
        ):
            ticket.status = TicketStatus.ASSIGNED

        # 记录分配历史
        self.db.add(
            TicketAssignment(
                ticket_id=ticket.id,
                assigned_from=previous_assignee,
                assigned_to=payload.assignee_id,
                assigned_by=operator_id,
                assign_reason=payload.assign_reason,
            )
        )
        # 记录分配日志
        self.db.add(
            TicketLog(
                ticket_id=ticket.id,
                operator_id=operator_id,
                operation_type="assign",
                old_status=previous_status,
                new_status=ticket.status,
                operation_content=(
                    f"分配给用户 {payload.assignee_id}"
                    + (f"：{payload.assign_reason}" if payload.assign_reason else "")
                ),
            )
        )
        self.db.commit()
        self.db.refresh(ticket)
        return ticket

    # 变更工单状态
    def change_status(
        self,
        ticket_id: int,
        payload: TicketStatusRequest,
        operator_id: int | None = None,
    ) -> Ticket:
        """按流转规则变更工单状态。"""
        ticket = self.get_ticket(ticket_id)
        self._apply_status(
            ticket,
            payload.status,
            operator_id=operator_id,
            remark=payload.remark,
        )
        self.db.commit()
        self.db.refresh(ticket)
        return ticket

    # 关闭工单
    def close_ticket(
        self,
        ticket_id: int,
        payload: TicketCloseRequest | None = None,
        operator_id: int | None = None,
    ) -> Ticket:
        """关闭工单；已关闭时返回冲突错误。"""
        ticket = self.get_ticket(ticket_id)
        if ticket.status == TicketStatus.CLOSED:
            raise ConflictError("工单已关闭")
        previous_status = ticket.status
        ticket.status = TicketStatus.CLOSED
        ticket.closed_at = datetime.now(timezone.utc)
        # 未记录解决时间时一并补上
        if ticket.resolved_at is None:
            ticket.resolved_at = ticket.closed_at
        content = None
        if payload is not None:
            content = payload.resolution or payload.remark
        self.db.add(
            TicketLog(
                ticket_id=ticket.id,
                operator_id=operator_id,
                operation_type="close",
                old_status=previous_status,
                new_status=ticket.status,
                operation_content=content or "关闭工单",
            )
        )
        self.db.commit()
        self.db.refresh(ticket)
        return ticket

    # 升级工单
    def escalate(
        self,
        ticket_id: int,
        payload: TicketEscalateRequest,
        operator_id: int | None = None,
    ) -> Ticket:
        """升级工单：至少提升到 high，转交主管并记录升级日志。"""
        ticket = self.get_ticket(ticket_id)
        if ticket.status == TicketStatus.CLOSED:
            raise BusinessError("工单已关闭，不可升级")

        priority = payload.priority or ticket.priority
        if priority not in TicketPriority.ALL:
            raise BusinessError(f"优先级不合法: {priority}")
        # 升级后优先级至少为 high
        if priority in (TicketPriority.LOW, TicketPriority.NORMAL):
            priority = TicketPriority.HIGH

        previous_status = ticket.status
        previous_assignee = ticket.assignee_id
        ticket.priority = priority
        ticket.status = TicketStatus.ESCALATED

        # 指定新处理人时记录转派记录
        if payload.assignee_id is not None:
            UserService(self.db).require_assignable(payload.assignee_id)
            ticket.assignee_id = payload.assignee_id
            self.db.add(
                TicketAssignment(
                    ticket_id=ticket.id,
                    assigned_from=previous_assignee,
                    assigned_to=payload.assignee_id,
                    assigned_by=operator_id,
                    assign_reason=f"工单升级：{payload.reason}",
                )
            )

        self.db.add(
            TicketLog(
                ticket_id=ticket.id,
                operator_id=operator_id,
                operation_type="escalate",
                old_status=previous_status,
                new_status=ticket.status,
                operation_content=payload.reason,
            )
        )
        self.db.commit()
        self.db.refresh(ticket)
        return ticket

    # 追加工单处理日志
    def add_log(
        self,
        ticket_id: int,
        payload: TicketLogCreate,
        operator_id: int | None = None,
    ) -> TicketLog:
        """追加工单处理记录，不改变工单状态。"""
        ticket = self.get_ticket(ticket_id)
        log = TicketLog(
            ticket_id=ticket.id,
            operator_id=operator_id,
            operation_type=payload.operation_type,
            old_status=ticket.status,
            new_status=ticket.status,
            operation_content=payload.operation_content,
        )
        self.db.add(log)
        self.db.commit()
        self.db.refresh(log)
        return log

    # 重新进行规则分类
    def classify(
        self,
        ticket_id: int,
        operator_id: int | None = None,
    ) -> TicketClassifyResponse:
        """重新做规则分类；结果变化时更新工单并写分类日志。"""
        ticket = self.get_ticket(ticket_id)
        result = classify_ticket(ticket.title, ticket.description or "", None)
        old_type = ticket.ticket_type
        old_priority = ticket.priority
        # 仅当类型或优先级发生变化时才更新并记录日志
        changed = (
            result["ticket_type"] != old_type
            or result["priority"] != old_priority
        )
        if changed:
            ticket.ticket_type = result["ticket_type"]
            ticket.priority = result["priority"]
            self.db.add(
                TicketLog(
                    ticket_id=ticket.id,
                    operator_id=operator_id,
                    operation_type="classify",
                    old_status=ticket.status,
                    new_status=ticket.status,
                    operation_content=(
                        f"类型 {old_type} → {result['ticket_type']}，"
                        f"优先级 {old_priority} → {result['priority']}"
                    ),
                )
            )
            self.db.commit()
            self.db.refresh(ticket)
        return TicketClassifyResponse(
            ticket_id=ticket.id,
            ticket_no=ticket.ticket_no,
            ticket_type=ticket.ticket_type or "other",
            priority=ticket.priority,
            confidence=result["confidence"],
            matched_keywords=result["matched_keywords"],
        )

    # ------------------------------------------------------------------ 统计
    # 工单统计概览
    def stats_overview(self) -> TicketStatsOut:
        """工单统计：各状态/优先级数量、今日新增与平均处理时长。"""
        by_status = {status: 0 for status in TicketStatus.ALL}
        by_priority = {priority: 0 for priority in TicketPriority.ALL}

        # 按状态聚合工单数量
        for status, count in self.db.execute(
            select(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status)
        ).all():
            by_status[status] = int(count)
        # 按优先级聚合工单数量
        for priority, count in self.db.execute(
            select(Ticket.priority, func.count(Ticket.id)).group_by(Ticket.priority)
        ).all():
            by_priority[priority] = int(count)

        total = sum(by_status.values())
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        # 统计今日新增工单数
        today_created = self.db.execute(
            select(func.count(Ticket.id)).where(Ticket.created_at >= today_start)
        ).scalar_one()

        # 计算已解决工单的平均处理时长（小时）
        rows = self.db.execute(
            select(Ticket.created_at, Ticket.resolved_at).where(
                Ticket.resolved_at.is_not(None)
            )
        ).all()
        durations: list[float] = []
        for created_at, resolved_at in rows:
            if created_at is None or resolved_at is None:
                continue
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            if resolved_at.tzinfo is None:
                resolved_at = resolved_at.replace(tzinfo=timezone.utc)
            durations.append((resolved_at - created_at).total_seconds() / 3600)
        avg_hours = round(sum(durations) / len(durations), 2) if durations else 0

        # 未关闭状态合计为处理中工单数
        open_count = sum(
            by_status.get(status, 0)
            for status in (
                TicketStatus.OPEN,
                TicketStatus.ASSIGNED,
                TicketStatus.IN_PROGRESS,
                TicketStatus.PENDING_CUSTOMER,
                TicketStatus.ESCALATED,
            )
        )
        return TicketStatsOut(
            total=total,
            by_status=by_status,
            by_priority=by_priority,
            today_created=int(today_created),
            avg_handling_hours=float(avg_hours),
            open_count=int(open_count),
            closed_count=by_status.get(TicketStatus.CLOSED, 0),
        )

    # ------------------------------------------------------------------ 内部
    # 校验并应用状态流转，同时写入日志
    def _apply_status(
        self,
        ticket: Ticket,
        target: str,
        *,
        operator_id: int | None = None,
        remark: str | None = None,
    ) -> Ticket:
        """校验并应用工单状态流转，同时写入 ticket_logs。"""
        if target not in TicketStatus.ALL:
            raise BusinessError(f"工单状态不合法: {target}")
        if ticket.status == TicketStatus.CLOSED:
            raise BusinessError("工单已关闭，不可再变更状态")
        # 状态未变化时直接返回
        if target == ticket.status:
            return ticket

        # 检查是否符合状态流转规则
        allowed = _ALLOWED_TRANSITIONS.get(ticket.status, set())
        if target not in allowed:
            raise BusinessError(
                f"不允许从 {ticket.status} 流转到 {target}，可流转状态: "
                f"{', '.join(sorted(allowed)) or '无'}"
            )

        previous_status = ticket.status
        ticket.status = target
        now = datetime.now(timezone.utc)
        # 解决/关闭时补充时间戳
        if target == TicketStatus.RESOLVED and ticket.resolved_at is None:
            ticket.resolved_at = now
        if target == TicketStatus.CLOSED:
            ticket.closed_at = now
            if ticket.resolved_at is None:
                ticket.resolved_at = now
        # 重新打开为处理中时清除关闭/解决时间
        if target == TicketStatus.IN_PROGRESS:
            ticket.closed_at = None
            if previous_status == TicketStatus.RESOLVED:
                ticket.resolved_at = None
        self.db.add(
            TicketLog(
                ticket_id=ticket.id,
                operator_id=operator_id,
                operation_type="status",
                old_status=previous_status,
                new_status=target,
                operation_content=remark or f"状态 {previous_status} → {target}",
            )
        )
        return ticket

    # 生成唯一工单号
    def _generate_ticket_no(self) -> str:
        """生成工单号：TK + 时间戳 + 随机后缀。"""
        now = datetime.now(timezone.utc)
        # 最多重试 5 次，冲突时回退到 uuid 后缀
        for _ in range(5):
            candidate = f"TK{now:%Y%m%d%H%M%S}{random.randint(0, 999):03d}"
            if self.repo.get_by(ticket_no=candidate) is None:
                return candidate
        return f"TK{now:%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}"
