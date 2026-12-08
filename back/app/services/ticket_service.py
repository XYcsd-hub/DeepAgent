"""工单服务：tickets / ticket_assignments / ticket_logs。

严格使用 24 表结构：
- 工单主表 tickets；
- 分配/转派记录 ticket_assignments；
- 状态与处理日志 ticket_logs；
- 不再使用 category/creator_id/tags/sla_due_at 等旧字段。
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

_SEVERITY_PRIORITY = {
    "urgent": TicketPriority.URGENT,
    "high": TicketPriority.HIGH,
    "normal": TicketPriority.NORMAL,
    "low": TicketPriority.LOW,
}

_VALID_SOURCES = ("manual", "complaint", "chat")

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


class TicketRepository(BaseRepository[Ticket]):
    """工单数据访问。"""

    model = Ticket


class TicketService:
    """工单业务逻辑。"""

    def __init__(self, db: Session) -> None:
        """初始化工单服务。"""
        self.db = db
        self.repo = TicketRepository(db)

    # ------------------------------------------------------------------ 查询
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
        if user_id is not None:
            stmt = stmt.join(Customer, Customer.id == Ticket.customer_id)
            count_stmt = count_stmt.join(Customer, Customer.id == Ticket.customer_id)
            conditions.append(Customer.account_user_id == user_id)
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

    def get_ticket(self, ticket_id: int) -> Ticket:
        """按 ID 获取工单。"""
        return self.repo.get_or_404(ticket_id, f"工单不存在: {ticket_id}")

    def get_ticket_by_no(self, ticket_no: str) -> Ticket:
        """按工单号获取工单，供工具复用。"""
        ticket = self.db.execute(
            select(Ticket).where(Ticket.ticket_no == str(ticket_no))
        ).scalar_one_or_none()
        if ticket is None:
            raise NotFoundError(f"工单不存在: {ticket_no}")
        return ticket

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

        assignee_id = payload.assignee_id
        if assignee_id is not None:
            UserService(self.db).require_assignable(assignee_id)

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

        if assignee_id is not None:
            self.db.add(
                TicketAssignment(
                    ticket_id=ticket.id,
                    assigned_to=assignee_id,
                    assigned_by=creator_id,
                    assign_reason="创建工单时分配",
                )
            )
        self.db.add(
            TicketLog(
                ticket_id=ticket.id,
                operator_id=creator_id,
                operation_type="create",
                new_status=status,
                operation_content="创建工单",
            )
        )
        if complaint is not None:
            complaint.ticket_id = ticket.id
        self.db.commit()
        self.db.refresh(ticket)
        return ticket

    # ------------------------------------------------------------------ 更新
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
        if data.get("assignee_id") is not None:
            UserService(self.db).require_assignable(data["assignee_id"])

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
        if ticket.status in (
            TicketStatus.OPEN,
            TicketStatus.ASSIGNED,
            TicketStatus.PENDING_CUSTOMER,
        ):
            ticket.status = TicketStatus.ASSIGNED

        self.db.add(
            TicketAssignment(
                ticket_id=ticket.id,
                assigned_from=previous_assignee,
                assigned_to=payload.assignee_id,
                assigned_by=operator_id,
                assign_reason=payload.assign_reason,
            )
        )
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
        if priority in (TicketPriority.LOW, TicketPriority.NORMAL):
            priority = TicketPriority.HIGH

        previous_status = ticket.status
        previous_assignee = ticket.assignee_id
        ticket.priority = priority
        ticket.status = TicketStatus.ESCALATED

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
    def stats_overview(self) -> TicketStatsOut:
        """工单统计：各状态/优先级数量、今日新增与平均处理时长。"""
        by_status = {status: 0 for status in TicketStatus.ALL}
        by_priority = {priority: 0 for priority in TicketPriority.ALL}

        for status, count in self.db.execute(
            select(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status)
        ).all():
            by_status[status] = int(count)
        for priority, count in self.db.execute(
            select(Ticket.priority, func.count(Ticket.id)).group_by(Ticket.priority)
        ).all():
            by_priority[priority] = int(count)

        total = sum(by_status.values())
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_created = self.db.execute(
            select(func.count(Ticket.id)).where(Ticket.created_at >= today_start)
        ).scalar_one()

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
        if target == ticket.status:
            return ticket

        allowed = _ALLOWED_TRANSITIONS.get(ticket.status, set())
        if target not in allowed:
            raise BusinessError(
                f"不允许从 {ticket.status} 流转到 {target}，可流转状态: "
                f"{', '.join(sorted(allowed)) or '无'}"
            )

        previous_status = ticket.status
        ticket.status = target
        now = datetime.now(timezone.utc)
        if target == TicketStatus.RESOLVED and ticket.resolved_at is None:
            ticket.resolved_at = now
        if target == TicketStatus.CLOSED:
            ticket.closed_at = now
            if ticket.resolved_at is None:
                ticket.resolved_at = now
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

    def _generate_ticket_no(self) -> str:
        """生成工单号：TK + 时间戳 + 随机后缀。"""
        now = datetime.now(timezone.utc)
        for _ in range(5):
            candidate = f"TK{now:%Y%m%d%H%M%S}{random.randint(0, 999):03d}"
            if self.repo.get_by(ticket_no=candidate) is None:
                return candidate
        return f"TK{now:%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}"
