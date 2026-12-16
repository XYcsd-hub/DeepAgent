"""转人工建单与去重测试。

核心流程：
1. 准备种子客户上下文（seeded_customer）
提供测试客户
pytest 夹具 seeded_customer 预先创建客户数据，为转人工测试提供 customer_id，无需在测试内重复建客户。

2. 低置信度创建转人工工单（test_low_confidence_creates_handoff_ticket）
验证 HandoffService 建单
在 session_scope 中调用 HandoffService(session).create_or_update_ticket，传入 customer_id、query="我要转人工"、intent 与 issues，断言返回 ticket 非空、source 为 chat 且标题包含“转人工”。

3. 重复请求去重（test_handoff_deduplicates_open_ticket）
验证开放工单复用
对同一客户先后两次调用 create_or_update_ticket，分别提交第一次与第二次的 issues，断言两次返回的工单 id 相同。"""

from __future__ import annotations


def test_low_confidence_creates_handoff_ticket(seeded_customer: dict) -> None:
    from app.database.postgres.connection import session_scope
    from app.services.handoff_service import HandoffService

    with session_scope() as session:
        ticket = HandoffService(session).create_or_update_ticket(
            customer_id=seeded_customer["id"],
            conversation_id=None,
            query="我要转人工",
            intent="general",
            issues=["系统无法确认问题"],
            requested_by=None,
        )
    assert ticket is not None
    assert ticket.source == "chat"
    assert "转人工" in ticket.title


def test_handoff_deduplicates_open_ticket(seeded_customer: dict) -> None:
    from app.database.postgres.connection import session_scope
    from app.services.handoff_service import HandoffService

    with session_scope() as session:
        first = HandoffService(session).create_or_update_ticket(
            customer_id=seeded_customer["id"],
            conversation_id=None,
            query="我要转人工",
            intent="general",
            issues=["第一次"],
            requested_by=None,
        )
        first_id = first.id
    with session_scope() as session:
        second = HandoffService(session).create_or_update_ticket(
            customer_id=seeded_customer["id"],
            conversation_id=None,
            query="我要转人工",
            intent="general",
            issues=["第二次"],
            requested_by=None,
        )
        second_id = second.id
    assert first_id == second_id
