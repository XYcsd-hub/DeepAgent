"""会话 / 消息接口测试（conversations + messages）。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.services import chat_service


def test_conversation_and_messages(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]
    created = client.post(
        "/api/v1/chat/conversations",
        headers=auth_headers,
        json={
            "session_id": f"conv-test-{suffix}",
            "title": "测试会话",
            "channel": "web",
        },
    )
    assert created.status_code == 200, created.text
    conversation = created.json()["data"]
    assert conversation["session_id"] == f"conv-test-{suffix}"
    assert conversation["user_id"] == 1
    assert conversation["status"] == "active"
    assert conversation["started_at"]

    conversation_id = conversation["id"]
    chat_service.persist_message(
        conversation_id,
        "user",
        "我的订单到哪了？",
        meta={"source": "test"},
        sender_id=1,
    )
    chat_service.persist_message(
        conversation_id,
        "assistant",
        "已为您查询，正在运输中。",
        meta={"intent": "logistics"},
        tool_calls=[{"tool": "get_tracking_info", "success": True}],
    )

    listing = client.get(
        "/api/v1/chat/conversations", headers=auth_headers
    )
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] >= 1

    detail = client.get(
        f"/api/v1/chat/conversations/{conversation_id}", headers=auth_headers
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["session_id"] == conversation["session_id"]

    messages = client.get(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
    )
    assert messages.status_code == 200
    items = messages.json()["data"]
    assert len(items) == 2
    assert items[0]["message_no"] == 1
    assert items[0]["sender_type"] == "user"
    assert items[0]["sender_id"] == 1
    assert items[0]["content"] == "我的订单到哪了？"
    assert items[0]["metadata"]["source"] == "test"
    assert items[1]["message_no"] == 2
    assert items[1]["sender_type"] == "agent"
    assert items[1]["metadata"]["tool_calls"][0]["tool"] == "get_tracking_info"

    closed = client.delete(
        f"/api/v1/chat/conversations/{conversation_id}", headers=auth_headers
    )
    assert closed.status_code == 200
    assert closed.json()["data"]["status"] == "closed"
    assert closed.json()["data"]["session_id"] == conversation["session_id"]


def test_conversation_isolation(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]

    def register(name: str) -> tuple[int, str]:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "username": f"chat_{name}_{suffix}",
                "email": f"chat_{name}_{suffix}@example.com",
                "password": "customer123",
            },
        )
        data = response.json()["data"]
        return data["user"]["id"], data["access_token"]

    user_a, token_a = register("a")
    user_b, token_b = register("b")

    conv_a = client.post(
        "/api/v1/chat/conversations",
        headers=auth_headers,
        json={"title": "A 的会话", "user_id": user_a},
    )
    conv_b = client.post(
        "/api/v1/chat/conversations",
        headers=auth_headers,
        json={"title": "B 的会话", "user_id": user_b},
    )
    assert conv_a.status_code == 200
    assert conv_b.status_code == 200
    id_a = conv_a.json()["data"]["id"]
    id_b = conv_b.json()["data"]["id"]

    headers_a = {"Authorization": f"Bearer {token_a}"}
    listing = client.get("/api/v1/chat/conversations", headers=headers_a)
    assert listing.status_code == 200
    ids = {item["id"] for item in listing.json()["data"]["items"]}
    assert id_a in ids
    assert id_b not in ids

    own = client.get(
        f"/api/v1/chat/conversations/{id_a}", headers=headers_a
    )
    assert own.status_code == 200
    other = client.get(
        f"/api/v1/chat/conversations/{id_b}", headers=headers_a
    )
    assert other.status_code == 403
    other_messages = client.get(
        f"/api/v1/chat/conversations/{id_b}/messages", headers=headers_a
    )
    assert other_messages.status_code == 403

    # customer 创建会话时 user_id 被强制为自己的账号
    own_created = client.post(
        "/api/v1/chat/conversations",
        headers=headers_a,
        json={"title": "自己的会话", "user_id": user_b},
    )
    assert own_created.status_code == 200
    assert own_created.json()["data"]["user_id"] == user_a


def test_duplicate_session_id(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]
    payload = {"session_id": f"conv-dup-{suffix}"}
    first = client.post(
        "/api/v1/chat/conversations", headers=auth_headers, json=payload
    )
    assert first.status_code == 200
    second = client.post(
        "/api/v1/chat/conversations", headers=auth_headers, json=payload
    )
    assert second.status_code == 409
