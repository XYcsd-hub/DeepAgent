"""会话 / 消息接口测试（conversations + messages）。

核心流程：
1. 自动建会话并落库消息（test_complete_auto_creates_conversation）
验证无 conversation_id 对话
带随机 session_id 调用 /chat/completions 断言返回 conversation_id，查询会话详情断言 session_id 与标题，查询消息列表断言至少两条且首条为用户问题、包含 assistant 回复。

2. 空标题回填与标题生成（test_existing_conversation_without_title_gets_backfilled / test_make_title_collapses_whitespace_and_truncates）
验证会话标题规则
先创建空标题会话再发起对话断言标题回填为问题文本；直接调用 _make_title 断言压缩空白、200 字符截断为 40 且空串返回空。

3. 流式事件携带会话（test_stream_done_includes_conversation_id）
验证 SSE done 字段
stream 请求 /chat/stream 解析 data 行，取 type=done 事件断言 data 含 conversation_id，并查询该会话消息数至少为 2。

4. 会话消息 CRUD（test_conversation_and_messages）
验证会话与消息接口
创建指定 session_id/title/channel 的会话断言字段与默认 active 状态，通过 chat_service.persist_message 写入用户与助手消息后查询列表、详情与消息，断言序号、sender_type、metadata 与 tool_calls，最后 DELETE 断言会话 closed。

5. 会话隔离与重复会话（test_conversation_isolation / test_duplicate_session_id）
验证用户隔离与唯一约束
管理员为两个用户建会话，用户 A 的列表仅含自己的会话，访问 B 的会话与消息返回 403，为客户建会话时 user_id 被强制为自己；重复创建相同 session_id 断言 409。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.services import chat_service


def test_complete_auto_creates_conversation(
    client: TestClient, auth_headers: dict
) -> None:
    """未传 conversation_id 时，应自动建会话并落库用户/助手消息。"""
    suffix = uuid.uuid4().hex[:8]
    session_id = f"auto-complete-{suffix}"

    response = client.post(
        "/api/v1/chat/completions",
        headers=auth_headers,
        json={"message": "你好，帮我查一下订单", "session_id": session_id},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    conversation_id = data.get("conversation_id")
    assert conversation_id, data

    detail = client.get(
        f"/api/v1/chat/conversations/{conversation_id}",
        headers=auth_headers,
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["session_id"] == session_id
    assert detail.json()["data"]["title"] == "你好，帮我查一下订单"

    messages = client.get(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
    )
    assert messages.status_code == 200, messages.text
    items = messages.json()["data"]
    assert len(items) >= 2
    assert items[0]["role"] == "user"
    assert items[0]["content"] == "你好，帮我查一下订单"
    assert any(item["role"] == "assistant" for item in items)


def test_existing_conversation_without_title_gets_backfilled(
    client: TestClient, auth_headers: dict
) -> None:
    """先建的空标题会话，在首条消息后应回填为问题文本。"""
    suffix = uuid.uuid4().hex[:8]
    created = client.post(
        "/api/v1/chat/conversations",
        headers=auth_headers,
        json={"session_id": f"backfill-{suffix}"},
    )
    assert created.status_code == 200, created.text
    conversation_id = created.json()["data"]["id"]

    response = client.post(
        "/api/v1/chat/completions",
        headers=auth_headers,
        json={
            "message": "我的退款到账了吗",
            "conversation_id": conversation_id,
        },
    )
    assert response.status_code == 200, response.text

    detail = client.get(
        f"/api/v1/chat/conversations/{conversation_id}",
        headers=auth_headers,
    )
    assert detail.json()["data"]["title"] == "我的退款到账了吗"


def test_make_title_collapses_whitespace_and_truncates() -> None:
    from app.services.chat_service import _make_title

    assert _make_title("  你好 \n 世界  ") == "你好 世界"
    assert len(_make_title("x" * 200)) == 40
    assert _make_title("") == ""


def test_stream_done_includes_conversation_id(
    client: TestClient, auth_headers: dict
) -> None:
    """流式对话的 done 事件应携带自动创建的 conversation_id。"""
    import json

    suffix = uuid.uuid4().hex[:8]
    session_id = f"auto-stream-{suffix}"
    events: list[dict] = []
    with client.stream(
        "POST",
        "/api/v1/chat/stream",
        headers=auth_headers,
        json={"message": "你好", "session_id": session_id},
    ) as response:
        assert response.status_code == 200, response.read()
        for line in response.iter_lines():
            if line.startswith("data:"):
                try:
                    events.append(json.loads(line[5:].strip()))
                except json.JSONDecodeError:
                    continue

    done = next(event for event in events if event.get("type") == "done")
    conversation_id = (done.get("data") or {}).get("conversation_id")
    assert conversation_id, done

    messages = client.get(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
    )
    assert messages.status_code == 200, messages.text
    assert len(messages.json()["data"]) >= 2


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
