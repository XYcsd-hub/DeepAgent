"""对话请求幂等测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_chat_idempotency_returns_same_task_no(
    client: TestClient, auth_headers: dict
) -> None:
    payload = {
        "message": "查订单",
        "session_id": "pytest-idem",
        "idempotency_key": "k-1",
    }
    first = client.post(
        "/api/v1/chat/completions", headers=auth_headers, json=payload
    )
    second = client.post(
        "/api/v1/chat/completions", headers=auth_headers, json=payload
    )
    assert first.status_code == second.status_code == 200
    assert first.json()["data"]["task_no"] == second.json()["data"]["task_no"]
    assert second.json()["data"].get("idempotent_replay") is True
