"""认证接口测试。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient


def test_login_success(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123"}
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["access_token"]
    assert data["refresh_token"]
    assert "admin" in data["user"]["roles"]
    assert data["user"]["role"] == "admin"
    assert data["user"]["is_active"] is True


def test_login_by_email(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin@example.com", "password": "admin123"},
    )
    assert response.status_code == 200, response.text


def test_login_wrong_password(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "bad-password"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == 40100


def test_me(client: TestClient, admin_token: str) -> None:
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["username"] == "admin"
    assert "admin" in data["roles"]


def test_me_without_token(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me")
    assert response.status_code in (401, 403)


def test_register_and_login(client: TestClient) -> None:
    suffix = uuid.uuid4().hex[:8]
    payload = {
        "username": f"tester_{suffix}",
        "email": f"tester_{suffix}@example.com",
        "password": "tester123",
        "phone": "13800009999",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code in (200, 201), response.text
    registered = response.json()["data"]
    assert registered["user"]["roles"] == ["customer"]

    login = client.post(
        "/api/v1/auth/login",
        json={"username": payload["username"], "password": payload["password"]},
    )
    assert login.status_code == 200, login.text


def test_update_me_only_contact_fields(client: TestClient) -> None:
    suffix = uuid.uuid4().hex[:8]
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "username": f"profile_{suffix}",
            "email": f"profile_{suffix}@example.com",
            "password": "profile123",
        },
    )
    assert registered.status_code in (200, 201), registered.text
    data = registered.json()["data"]
    token = data["access_token"]
    user_id = data["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    new_email = f"updated_{suffix}@example.com"
    updated = client.put(
        "/api/v1/auth/me",
        headers=headers,
        json={"email": new_email, "phone": "13900001111"},
    )
    assert updated.status_code == 200, updated.text
    profile = updated.json()["data"]
    assert profile["id"] == user_id
    assert profile["email"] == new_email
    assert profile["phone"] == "13900001111"
    assert profile["roles"] == ["customer"]

    refreshed = client.get("/api/v1/auth/me", headers=headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["data"]["email"] == new_email
    assert refreshed.json()["data"]["phone"] == "13900001111"

    # 角色/状态字段不在自助更新范围内，显式提交会被拒绝
    privilege = client.put(
        "/api/v1/auth/me",
        headers=headers,
        json={"role_codes": ["admin"]},
    )
    assert privilege.status_code == 422
    still_customer = client.get("/api/v1/auth/me", headers=headers)
    assert still_customer.json()["data"]["roles"] == ["customer"]

    # 空请求体同样拒绝
    empty = client.put("/api/v1/auth/me", headers=headers, json={})
    assert empty.status_code == 422

    conflict = client.put(
        "/api/v1/auth/me",
        headers=headers,
        json={"email": "admin@example.com"},
    )
    assert conflict.status_code == 409


def test_update_me_without_token(client: TestClient) -> None:
    response = client.put("/api/v1/auth/me", json={"phone": "13900002222"})
    assert response.status_code in (401, 403)


def test_refresh_token(client: TestClient) -> None:
    login = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123"}
    )
    refresh_token = login.json()["data"]["refresh_token"]
    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh_token}
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["access_token"]


def test_disabled_user_cannot_login(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]
    username = f"disabled_{suffix}"
    created = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": "disabled123",
            "user_type": "staff",
            "status": 0,
            "role_codes": ["agent"],
        },
    )
    assert created.status_code in (200, 201), created.text
    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "disabled123"},
    )
    assert login.status_code == 403
