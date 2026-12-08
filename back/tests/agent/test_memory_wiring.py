"""记忆写入与检索接线测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_keyword_search_uses_local_memory() -> None:
    from app.harness.memory_manager.memory_manager import memory_manager

    memory_manager.remember("customer", "1", "客户偏好顺丰快递", scope="profile")
    results = memory_manager.retriever.keyword_search(
        "顺丰", owner_id="1", limit=5
    )
    assert results
    assert "顺丰" in results[0]["content"]
    assert results[0]["score"] > 0


def test_chat_writes_summary_memory(
    client: TestClient, auth_headers: dict
) -> None:
    from app.harness.memory_manager.memory_manager import memory_manager

    response = client.post(
        "/api/v1/chat/completions",
        headers=auth_headers,
        json={"message": "查订单 ORD20261201001", "session_id": "pytest-mem"},
    )
    assert response.status_code == 200, response.text
    assert memory_manager.summary.get("pytest-mem") or memory_manager.get_short_term(
        "pytest-mem"
    )
    snapshot = memory_manager.snapshot()
    assert snapshot["short_term"]
    assert "stats" in snapshot
