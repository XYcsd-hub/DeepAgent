"""安全回归测试：聊天鉴权、平台权限、客户数据隔离。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient


def _register_customer(client: TestClient) -> tuple[int, str]:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/api/v1/auth/register",
        json={
            "username": f"sec_{suffix}",
            "email": f"sec_{suffix}@example.com",
            "password": "security123",
        },
    )
    assert response.status_code in (200, 201), response.text
    data = response.json()["data"]
    return data["user"]["id"], data["access_token"]


def _link_customer(
    client: TestClient, admin_headers: dict, user_id: int
) -> dict:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/api/v1/customers",
        headers=admin_headers,
        json={
            "customer_no": f"CUST-SEC-{suffix}",
            "customer_name": f"安全测试客户{suffix}",
            "account_user_id": user_id,
            "phone": "13700001234",
            "status": 1,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_chat_requires_authentication(client: TestClient) -> None:
    post = client.post(
        "/api/v1/chat/completions", json={"message": "你好"}
    )
    assert post.status_code in (401, 403)

    stream_post = client.post(
        "/api/v1/chat/stream", json={"message": "你好"}
    )
    assert stream_post.status_code in (401, 403)

    stream_get = client.get(
        "/api/v1/chat/stream", params={"message": "你好"}
    )
    assert stream_get.status_code in (401, 403)


def test_auth_responses_do_not_expose_password_hash(
    client: TestClient, admin_token: str
) -> None:
    login = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123"}
    )
    assert login.status_code == 200
    login_text = login.text.lower()
    assert "password_hash" not in login_text
    assert "hashed_password" not in login_text

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert me.status_code == 200
    me_text = me.text.lower()
    assert "password_hash" not in me_text
    assert "hashed_password" not in me_text


def test_anonymous_cannot_read_events(client: TestClient) -> None:
    response = client.get("/api/v1/events")
    assert response.status_code in (401, 403)


def test_customer_cannot_access_staff_platform_apis(
    client: TestClient,
) -> None:
    _, token = _register_customer(client)
    headers = {"Authorization": f"Bearer {token}"}

    for path in (
        "/api/v1/tools",
        "/api/v1/harness/overview",
        "/api/v1/monitor/overview",
        "/api/v1/agents",
        "/api/v1/tasks",
        "/api/v1/events",
        "/api/v1/skills",
        "/api/v1/memory/1",
    ):
        response = client.get(path, headers=headers)
        assert response.status_code == 403, f"{path}: {response.text}"

    execute = client.post(
        "/api/v1/tools/get_order/execute",
        headers=headers,
        json={"arguments": {"order_no": "ORD20261201001"}},
    )
    assert execute.status_code == 403


def test_unlinked_customer_cannot_list_business_data(
    client: TestClient,
) -> None:
    """未绑定客户档案的账号不能通过列表接口读取全量业务数据。"""
    _, token = _register_customer(client)
    headers = {"Authorization": f"Bearer {token}"}
    for path in (
        "/api/v1/orders",
        "/api/v1/logistics",
        "/api/v1/refunds",
        "/api/v1/complaints",
        "/api/v1/tickets",
    ):
        response = client.get(path, headers=headers)
        assert response.status_code == 403, f"{path}: {response.text}"


def test_customer_chat_cannot_cross_customer_boundary(
    client: TestClient, auth_headers: dict
) -> None:
    user_a, token_a = _register_customer(client)
    user_b, _ = _register_customer(client)
    customer_a = _link_customer(client, auth_headers, user_a)
    customer_b = _link_customer(client, auth_headers, user_b)
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # 伪造他人 customer_id
    forged = client.post(
        "/api/v1/chat/completions",
        headers=headers_a,
        json={"message": "你好", "customer_id": customer_b["id"]},
    )
    assert forged.status_code == 403, forged.text

    forged_stream = client.post(
        "/api/v1/chat/stream",
        headers=headers_a,
        json={"message": "你好", "customer_id": customer_b["id"]},
    )
    assert forged_stream.status_code == 403, forged_stream.text

    # 使用他人会话
    conversation_b = client.post(
        "/api/v1/chat/conversations",
        headers=auth_headers,
        json={
            "title": "B 的会话",
            "user_id": user_b,
            "customer_id": customer_b["id"],
        },
    )
    assert conversation_b.status_code == 200, conversation_b.text
    forged_conversation = client.post(
        "/api/v1/chat/completions",
        headers=headers_a,
        json={
            "message": "你好",
            "conversation_id": conversation_b.json()["data"]["id"],
        },
    )
    assert forged_conversation.status_code == 403, forged_conversation.text

    # 复用他人 session_id 也不应自动接入他人会话
    forged_session = client.post(
        "/api/v1/chat/completions",
        headers=headers_a,
        json={
            "message": "你好",
            "session_id": conversation_b.json()["data"]["session_id"],
        },
    )
    assert forged_session.status_code == 403, forged_session.text

    forged_stream_session = client.post(
        "/api/v1/chat/stream",
        headers=headers_a,
        json={
            "message": "你好",
            "session_id": conversation_b.json()["data"]["session_id"],
        },
    )
    assert forged_stream_session.status_code == 403, forged_stream_session.text

    # 使用自己的 customer_id 正常对话
    own = client.post(
        "/api/v1/chat/completions",
        headers=headers_a,
        json={"message": "你好", "customer_id": customer_a["id"]},
    )
    assert own.status_code == 200, own.text
    assert own.json()["data"].get("answer")


def test_customer_chat_write_tool_is_denied(
    client: TestClient, auth_headers: dict
) -> None:
    user_a, token_a = _register_customer(client)
    customer_a = _link_customer(client, auth_headers, user_a)
    headers_a = {"Authorization": f"Bearer {token_a}"}

    response = client.post(
        "/api/v1/chat/completions",
        headers=headers_a,
        json={
            "message": "帮我取消订单 ORD20261201001",
            "customer_id": customer_a["id"],
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    cancel_calls = [
        call
        for call in (data.get("tool_calls") or [])
        if call.get("tool") == "cancel_order"
    ]
    # 若规划器产生取消调用，必须全部被权限拒绝
    assert all(not call.get("success") for call in cancel_calls)
