"""认证接口测试。

核心流程：
1. 登录成功与失败（test_login_success / test_login_by_email / test_login_wrong_password）
验证登录凭证
用 admin/admin123 登录断言返回 access_token、refresh_token 与 admin 角色；用邮箱登录断言 200；错误密码断言 401 且 code=40100。

2. 当前用户与刷新令牌（test_me / test_me_without_token / test_refresh_token）
验证会话接口
携带 admin_token GET /auth/me 断言用户名与角色，无 token 断言 401/403；用登录得到的 refresh_token 调用 /auth/refresh 断言返回新 access_token。

3. 注册并绑定客户档案（test_register_creates_bound_customer_profile / test_register_and_login）
验证公开注册链路
用唯一用户名邮箱注册并断言返回 token、角色为 customer；用新 token 查询客户列表断言仅一条且 account_user_id 等字段匹配，订单、物流、退款、投诉、工单列表 total 均为 0；再用用户名密码登录断言 200。

4. 资料自助更新边界（test_update_me_only_contact_fields / test_update_me_without_token）
验证仅可修改联系方式
注册用户后 PUT /auth/me 修改 email 与 phone 断言生效并再次查询确认；提交 role_codes 或空 JSON 返回 422 且角色不变，提交已占用邮箱返回 409；无 token 更新返回 401/403。

5. 禁用账号禁止登录（test_disabled_user_cannot_login）
验证 status=0 拦截
管理员创建 status=0 的 agent 用户，再用该账号密码登录断言返回 403。"""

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


def test_register_creates_bound_customer_profile(client: TestClient) -> None:
    """公开注册应同时创建并绑定客户档案，使客户权限内功能可用。"""
    suffix = uuid.uuid4().hex[:8]
    payload = {
        "username": f"newcust_{suffix}",
        "email": f"newcust_{suffix}@example.com",
        "password": "customer123",
        "phone": "13800002222",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code in (200, 201), response.text
    data = response.json()["data"]
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    user_id = data["user"]["id"]

    listing = client.get("/api/v1/customers", headers=headers)
    assert listing.status_code == 200, listing.text
    page = listing.json()["data"]
    assert page["total"] == 1
    profile = page["items"][0]
    assert profile["account_user_id"] == user_id
    assert profile["customer_name"] == payload["username"]
    assert profile["email"] == payload["email"]
    assert profile["phone"] == payload["phone"]

    for path in (
        "/api/v1/orders",
        "/api/v1/logistics",
        "/api/v1/refunds",
        "/api/v1/complaints",
        "/api/v1/tickets",
    ):
        resp = client.get(path, headers=headers)
        assert resp.status_code == 200, f"{path}: {resp.text}"
        assert resp.json()["data"]["total"] == 0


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
