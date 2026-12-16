"""会话转人工：创建或复用未关闭工单，并追加处理日志。

核心业务流程：
1. 校验客户归属，无客户则直接返回 None。
2. 查找同一会话（或 24 小时内同客户）尚未关闭的工单：
   - 已存在则追加一条 handoff 处理日志并复用；
   - 不存在则构造高优先级 chat 来源工单并调用工单服务创建。

核心流程：
1. 客户归属校验（HandoffService.create_or_update_ticket）
确认建单前提
检查传入的 customer_id 是否存在，无客户归属的会话直接返回 None，同时清洗问题列表。

2. 未关闭工单查找（HandoffService._find_open_ticket）
复用已有工单
优先按 conversation_id 查找未关闭工单，未指定会话时按客户 24 小时内创建的 chat 来源未关闭工单匹配。

3. 复用并追加日志（HandoffService.create_or_update_ticket）
记录转人工补充
找到未关闭工单时写入一条 operation_type 为 handoff 的 TicketLog，记录补充问题后提交并返回原工单。

4. 新建转人工工单（TicketService.create_ticket）
创建高优先级工单
无未关闭工单时拼接用户原话、意图与问题列表，构造 source=chat、priority=high 的 TicketCreate 并交由工单服务创建。
"""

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


# 转人工建单服务：负责工单复用与新建
class HandoffService:
    """转人工建单服务：同一会话/客户 24 小时内复用未关闭工单。"""

    # 初始化转人工服务，注入数据库会话
    def __init__(self, db: Session) -> None:
        self.db = db

    # 创建或更新转人工工单；无客户归属时返回 None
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
        # 没有客户归属的会话无法建立工单，直接跳过
        if customer_id is None:
            return None
        # 过滤空白问题项，统一转为字符串
        issues = [str(item) for item in (issues or []) if str(item).strip()]
        existing = self._find_open_ticket(customer_id, conversation_id)
        if existing is not None:
            # 已有未关闭工单：不重复建单，仅追加一条转人工补充日志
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

        # 无未关闭工单：拼接用户原话、意图与问题列表，创建高优先级 chat 工单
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

    # 查找未关闭的转人工工单（优先按会话，否则按客户 24 小时窗口）
    def _find_open_ticket(
        self, customer_id: int, conversation_id: int | None
    ) -> Ticket | None:
        """查找未关闭的转人工工单。"""
        conditions: list[Any] = [
            Ticket.status != TicketStatus.CLOSED,
        ]
        if conversation_id is not None:
            # 指定了会话：匹配同一会话下未关闭的工单
            conditions.append(Ticket.conversation_id == conversation_id)
        else:
            # 未指定会话：匹配该客户 24 小时内创建的 chat 来源未关闭工单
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
