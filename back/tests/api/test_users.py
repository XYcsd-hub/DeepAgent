"""用户身份管理接口测试（认证/RBAC 基础能力）。"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient


def _unique(prefix: str = "user") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _create_user(
    client: TestClient, headers: dict, suffix: str, **overrides
) -> dict:
    payload = {
        "username": f"user_{suffix}",
        "email": f"user_{suffix}@example.com",
        "password": "password123",
        "phone": "13700000000",
        "user_type": "staff",
        "status": 1,
        "role_codes": ["agent"],
    }
    payload.update(overrides)
    response = client.post("/api/v1/users", headers=headers, json=payload)
    assert response.status_code in (200, 201), response.text
    return response.json()["data"]


def _create_payload(username: str, **overrides) -> dict:
    payload = {
        "username": username,
        "email": f"{username}@example.com",
        "password": "password123",
        "user_type": "staff",
        "role_codes": ["agent"],
    }
    payload.update(overrides)
    return payload


def test_admin_user_crud(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]
    user = _create_user(client, auth_headers, suffix)
    assert user["roles"] == ["agent"]
    assert user["is_active"] is True

    listing = client.get(
        "/api/v1/users", headers=auth_headers, params={"keyword": f"user_{suffix}"}
    )
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] == 1

    updated = client.put(
        f"/api/v1/users/{user['id']}",
        headers=auth_headers,
        json={"status": 0, "role_codes": ["ticket_handler"]},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["status"] == 0
    assert updated.json()["data"]["roles"] == ["ticket_handler"]

    reset = client.post(
        f"/api/v1/users/{user['id']}/reset-password",
        headers=auth_headers,
        json={"new_password": "newpassword123"},
    )
    assert reset.status_code == 200

    deleted = client.delete(f"/api/v1/users/{user['id']}", headers=auth_headers)
    assert deleted.status_code == 200


def test_agent_cannot_list_users(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]
    user = _create_user(client, auth_headers, suffix)
    login = client.post(
        "/api/v1/auth/login",
        json={"username": user["username"], "password": "password123"},
    )
    token = login.json()["data"]["access_token"]
    response = client.get(
        "/api/v1/users", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 403


def test_create_user_rejects_duplicate_username(
    client: TestClient, auth_headers: dict
) -> None:
    suffix = _unique("dupname")
    created = _create_user(client, auth_headers, suffix)

    duplicate = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json=_create_payload(created["username"], email=f"other_{suffix}@example.com"),
    )
    assert duplicate.status_code == 409
    assert "用户名" in duplicate.json()["message"]


def test_create_user_rejects_duplicate_email(
    client: TestClient, auth_headers: dict
) -> None:
    suffix = _unique("dupemail")
    created = _create_user(client, auth_headers, suffix)

    duplicate = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json=_create_payload(f"other_{suffix}", email=created["email"]),
    )
    assert duplicate.status_code == 409
    assert "邮箱" in duplicate.json()["message"]


def test_create_user_rejects_unknown_role(
    client: TestClient, auth_headers: dict
) -> None:
    suffix = _unique("badrole")
    response = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json=_create_payload(suffix, role_codes=["ghost"]),
    )
    assert response.status_code == 400
    assert "角色不存在" in response.json()["message"]


@pytest.mark.parametrize("user_type", ["root", "ADMIN", ""])
def test_create_user_rejects_invalid_user_type(
    client: TestClient, auth_headers: dict, user_type: str
) -> None:
    suffix = _unique("badtype")
    response = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json=_create_payload(suffix, user_type=user_type),
    )
    assert response.status_code == 422


def test_create_user_requires_role_codes(
    client: TestClient, auth_headers: dict
) -> None:
    payload = _create_payload(_unique("norole"))
    payload.pop("role_codes")
    response = client.post("/api/v1/users", headers=auth_headers, json=payload)
    assert response.status_code == 422


def test_multi_role_user_merges_permissions(
    client: TestClient, auth_headers: dict
) -> None:
    suffix = _unique("multi")
    agent_only = _create_user(
        client, auth_headers, f"{suffix}_agent", role_codes=["agent"]
    )
    handler_only = _create_user(
        client, auth_headers, f"{suffix}_handler", role_codes=["ticket_handler"]
    )
    both = _create_user(
        client,
        auth_headers,
        f"{suffix}_both",
        role_codes=["agent", "ticket_handler"],
    )

    assert set(both["roles"]) == {"agent", "ticket_handler"}
    assert set(both["permissions"]) == set(agent_only["permissions"]) | set(
        handler_only["permissions"]
    )


def test_list_users_filters_by_role_and_status(
    client: TestClient, auth_headers: dict
) -> None:
    prefix = _unique("filter")
    _create_user(
        client, auth_headers, f"{prefix}_active", role_codes=["supervisor"], status=1
    )
    _create_user(
        client, auth_headers, f"{prefix}_disabled", role_codes=["agent"], status=0
    )

    by_role = client.get(
        "/api/v1/users",
        headers=auth_headers,
        params={"keyword": prefix, "role": "supervisor"},
    )
    assert by_role.status_code == 200
    role_items = by_role.json()["data"]["items"]
    assert len(role_items) == 1
    assert role_items[0]["roles"] == ["supervisor"]

    by_status = client.get(
        "/api/v1/users",
        headers=auth_headers,
        params={"keyword": prefix, "status": 0},
    )
    assert by_status.status_code == 200
    status_items = by_status.json()["data"]["items"]
    assert len(status_items) == 1
    assert status_items[0]["status"] == 0


def test_list_users_query_count_is_constant(
    client: TestClient, auth_headers: dict
) -> None:
    """用户列表不应随用户数量增加而逐行查询角色与权限（N+1）。"""
    from sqlalchemy import event

    from app.database.postgres.connection import get_engine

    prefix = _unique("nplus1")
    for index in range(5):
        _create_user(client, auth_headers, f"{prefix}_{index}")

    statements: list[str] = []

    def _record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.lower())

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", _record)
    try:
        response = client.get(
            "/api/v1/users",
            headers=auth_headers,
            params={"keyword": prefix, "page_size": 10},
        )
    finally:
        event.remove(engine, "before_cursor_execute", _record)

    assert response.status_code == 200
    assert response.json()["data"]["total"] == 5
    # 当前用户 RBAC 解析（角色/权限各 1 条，权限查询也连接 user_roles）
    # + 列表批量解析（角色 1 条、权限 1 条）。用户数增加时保持常数。
    assert len([sql for sql in statements if "user_roles" in sql]) <= 4
    assert len([sql for sql in statements if "role_permissions" in sql]) <= 2


def test_update_user_rejects_duplicate_email(
    client: TestClient, auth_headers: dict
) -> None:
    suffix = _unique("update")
    first = _create_user(client, auth_headers, f"{suffix}_a")
    second = _create_user(client, auth_headers, f"{suffix}_b")

    response = client.put(
        f"/api/v1/users/{second['id']}",
        headers=auth_headers,
        json={"email": first["email"]},
    )
    assert response.status_code == 409
    assert "邮箱" in response.json()["message"]


def test_update_user_rejects_empty_role_codes(
    client: TestClient, auth_headers: dict
) -> None:
    user = _create_user(client, auth_headers, _unique("emptyroles"))
    response = client.put(
        f"/api/v1/users/{user['id']}",
        headers=auth_headers,
        json={"role_codes": []},
    )
    assert response.status_code == 422


def test_delete_self_forbidden(client: TestClient, auth_headers: dict) -> None:
    me = client.get("/api/v1/auth/me", headers=auth_headers)
    assert me.status_code == 200
    user_id = me.json()["data"]["id"]

    response = client.delete(f"/api/v1/users/{user_id}", headers=auth_headers)
    assert response.status_code == 400
    assert "当前登录账号" in response.json()["message"]


def test_delete_user_with_conversation_returns_conflict(
    client: TestClient, auth_headers: dict, db_session
) -> None:
    from app.database.postgres.models import Conversation

    user = _create_user(client, auth_headers, _unique("withconv"))
    db_session.add(
        Conversation(
            session_id=f"session_{uuid.uuid4().hex[:12]}",
            user_id=user["id"],
            status="active",
        )
    )
    db_session.commit()

    response = client.delete(f"/api/v1/users/{user['id']}", headers=auth_headers)
    assert response.status_code == 409
    assert "关联业务数据" in response.json()["message"]


def test_reset_password_generated_password_can_login(
    client: TestClient, auth_headers: dict
) -> None:
    user = _create_user(client, auth_headers, _unique("reset"))

    response = client.post(
        f"/api/v1/users/{user['id']}/reset-password", headers=auth_headers
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["new_password"]
    assert len(data["new_password"]) >= 6

    login = client.post(
        "/api/v1/auth/login",
        json={"username": user["username"], "password": data["new_password"]},
    )
    assert login.status_code == 200, login.text


def test_agent_cannot_create_or_delete_users(
    client: TestClient, auth_headers: dict
) -> None:
    agent = _create_user(client, auth_headers, _unique("staffagent"))
    victim = _create_user(client, auth_headers, _unique("victim"))
    login = client.post(
        "/api/v1/auth/login",
        json={"username": agent["username"], "password": "password123"},
    )
    agent_headers = {
        "Authorization": f"Bearer {login.json()['data']['access_token']}"
    }

    created = client.post(
        "/api/v1/users",
        headers=agent_headers,
        json=_create_payload(_unique("forbidden")),
    )
    assert created.status_code == 403

    deleted = client.delete(
        f"/api/v1/users/{victim['id']}", headers=agent_headers
    )
    assert deleted.status_code == 403
