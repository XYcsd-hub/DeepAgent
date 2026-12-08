"""转人工建单与去重测试。"""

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
