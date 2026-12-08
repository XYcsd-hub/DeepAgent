"""会话转人工：创建或复用未关闭工单，并追加处理日志。"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import TicketStatus
from app.database.postgres.models import Ticket, TicketLog
from app.schemas.ticket import TicketCreate
from app.services.ticket_service import TicketService

logger = logging.getLogger(__name__)


class HandoffService:
    """转人工建单服务：同一会话/客户 24 小时内复用未关闭工单。"""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create_or_update_ticket(
        self,
        *,
        customer_id: int,
        conversation_id: int | None,
        query: str,
        intent: str,
        issues: list[str] | None = None,
        requested_by: int | None = None,
    ) -> Ticket | None:
        """创建或更新转人工工单；无客户归属时返回 None。"""
        if customer_id is None:
            return None
        issues = [str(item) for item in (issues or []) if str(item).strip()]
        existing = self._find_open_ticket(customer_id, conversation_id)
        if existing is not None:
            self.db.add(
                TicketLog(
                    ticket_id=existing.id,
                    operator_id=requested_by,
                    operation_type="handoff",
                    old_status=existing.status,
                    new_status=existing.status,
                    operation_content=(
                        "转人工补充：" + "；".join(issues) if issues else "再次请求转人工"
                    ),
                )
            )
            self.db.commit()
            self.db.refresh(existing)
            return existing

        description = (
            f"会话转人工。用户原话：{str(query or '')[:500]}\n"
            f"意图：{intent or 'general'}\n"
            f"问题：{'; '.join(issues) or '未提供'}"
        )
        payload = TicketCreate(
            source="chat",
            ticket_type="other",
            priority="high",
            title=f"会话转人工：{str(query or '')[:40] or '客户请求人工客服'}",
            description=description,
            customer_id=customer_id,
            conversation_id=conversation_id,
        )
        return TicketService(self.db).create_ticket(payload, creator_id=requested_by)

    def _find_open_ticket(
        self, customer_id: int, conversation_id: int | None
    ) -> Ticket | None:
        """查找未关闭的转人工工单。"""
        conditions: list[Any] = [
            Ticket.status != TicketStatus.CLOSED,
        ]
        if conversation_id is not None:
            conditions.append(Ticket.conversation_id == conversation_id)
        else:
            since = datetime.now(timezone.utc) - timedelta(hours=24)
            conditions.extend(
                [
                    Ticket.customer_id == customer_id,
                    Ticket.source == "chat",
                    Ticket.created_at >= since,
                ]
            )
        stmt = (
            select(Ticket)
            .where(*conditions)
            .order_by(Ticket.id.desc())
            .limit(1)
        )
        return self.db.execute(stmt).scalar_one_or_none()


__all__ = ["HandoffService"]
