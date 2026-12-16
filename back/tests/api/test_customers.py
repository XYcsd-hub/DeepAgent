"""客户管理接口测试（customers + customer_memberships）。

核心流程：
1. 客户与会员 CRUD（test_customer_crud_with_membership）
验证创建查询更新删除
使用 _payload 生成唯一客户并通过 POST /api/v1/customers 创建，断言 201 及 membership 字段，随后按关键字列表、查询详情、PUT 更新名称与积分、DELETE 删除。

2. 会员等级筛选（test_customer_membership_filter）
验证过滤条件
分别创建 silver 与 platinum 客户，携带 membership_level=platinum 与 keyword 查询列表，断言 total=1 且命中 platinum 客户，最后清理数据。

3. 重复客户编号（test_duplicate_customer_no）
验证唯一约束
用相同载荷连续两次创建客户，断言首次 201、第二次 409，并删除已创建客户。

4. 客户数据隔离（test_customer_data_isolation）
验证跨账号访问控制
注册两个客户账号并通过 customer_for_user 绑定档案，以 A 的 token 查询列表断言只看到自己，访问 B 详情与创建客户均返回 403，最后清理客户。

5. 历史账号档案补绑（test_backfill_customer_profiles_for_unbound_account）
验证补绑脚本可重复执行
创建未绑定档案的 customer 账号并登录，确认访问订单列表 403，运行 scripts.backfill_customer_profiles.run_backfill 后该账号可查询客户列表且订单接口 200，再次运行不再重复绑定。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient


def _payload(suffix: str, **overrides) -> dict:
    data = {
        "customer_no": f"CUST-{suffix}",
        "customer_name": f"客户{suffix}",
        "phone": "13800001234",
        "email": f"customer_{suffix}@example.com",
        "company": "测试公司",
        "customer_source": "web",
        "customer_level": "vip",
        "status": 1,
        "remark": "pytest",
        "membership_level": "gold",
        "points": 100,
        "growth_value": 50,
        "membership_status": 1,
    }
    data.update(overrides)
    return data


def test_customer_crud_with_membership(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]
    created = client.post(
        "/api/v1/customers", headers=auth_headers, json=_payload(suffix)
    )
    assert created.status_code == 201, created.text
    customer = created.json()["data"]
    assert customer["customer_name"] == f"客户{suffix}"
    assert customer["customer_no"] == f"CUST-{suffix}"
    assert customer["membership"]["membership_level"] == "gold"
    assert customer["membership"]["points"] == 100

    listing = client.get(
        "/api/v1/customers",
        headers=auth_headers,
        params={"keyword": f"CUST-{suffix}"},
    )
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] == 1

    detail = client.get(
        f"/api/v1/customers/{customer['id']}", headers=auth_headers
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["membership"]["growth_value"] == 50

    updated = client.put(
        f"/api/v1/customers/{customer['id']}",
        headers=auth_headers,
        json={"customer_name": "更新后的客户", "points": 200},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["customer_name"] == "更新后的客户"
    assert updated.json()["data"]["membership"]["points"] == 200

    deleted = client.delete(
        f"/api/v1/customers/{customer['id']}", headers=auth_headers
    )
    assert deleted.status_code == 200


def test_customer_membership_filter(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]
    first = client.post(
        "/api/v1/customers",
        headers=auth_headers,
        json=_payload(f"{suffix}a", membership_level="silver"),
    )
    second = client.post(
        "/api/v1/customers",
        headers=auth_headers,
        json=_payload(f"{suffix}b", membership_level="platinum"),
    )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text

    response = client.get(
        "/api/v1/customers",
        headers=auth_headers,
        params={"membership_level": "platinum", "keyword": suffix},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["total"] == 1
    assert data["items"][0]["customer_no"] == f"CUST-{suffix}b"

    for customer in (first.json()["data"], second.json()["data"]):
        client.delete(f"/api/v1/customers/{customer['id']}", headers=auth_headers)


def test_duplicate_customer_no(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]
    payload = _payload(suffix)
    created = client.post("/api/v1/customers", headers=auth_headers, json=payload)
    assert created.status_code == 201
    duplicate = client.post("/api/v1/customers", headers=auth_headers, json=payload)
    assert duplicate.status_code == 409
    client.delete(
        f"/api/v1/customers/{created.json()['data']['id']}", headers=auth_headers
    )


def test_customer_data_isolation(
    client: TestClient, auth_headers: dict, customer_for_user
) -> None:
    suffix = uuid.uuid4().hex[:8]

    def register(name: str) -> tuple[int, str]:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "username": f"{name}_{suffix}",
                "email": f"{name}_{suffix}@example.com",
                "password": "customer123",
            },
        )
        assert response.status_code in (200, 201), response.text
        data = response.json()["data"]
        return data["user"]["id"], data["access_token"]

    user_a, token_a = register("a")
    user_b, _ = register("b")

    customer_a = customer_for_user(user_a)
    customer_b = customer_for_user(user_b)
    id_a = customer_a["id"]
    id_b = customer_b["id"]

    headers_a = {"Authorization": f"Bearer {token_a}"}
    listing = client.get("/api/v1/customers", headers=headers_a)
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] == 1
    assert listing.json()["data"]["items"][0]["id"] == id_a

    own = client.get(f"/api/v1/customers/{id_a}", headers=headers_a)
    assert own.status_code == 200
    other = client.get(f"/api/v1/customers/{id_b}", headers=headers_a)
    assert other.status_code == 403

    forbidden = client.post(
        "/api/v1/customers", headers=headers_a, json=_payload(f"{suffix}c")
    )
    assert forbidden.status_code == 403

    for customer_id in (id_a, id_b):
        client.delete(f"/api/v1/customers/{customer_id}", headers=auth_headers)


def test_backfill_customer_profiles_for_unbound_account(
    client: TestClient, auth_headers: dict
) -> None:
    """补绑脚本应为 customer 角色且未绑定的历史账号创建档案，且可重复执行。"""
    from scripts.backfill_customer_profiles import run_backfill

    suffix = uuid.uuid4().hex[:8]
    username = f"legacycust_{suffix}"
    password = "customer123"
    created = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": password,
            "user_type": "customer",
            "role_codes": ["customer"],
        },
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["data"]["id"]

    login = client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
    assert client.get("/api/v1/orders", headers=headers).status_code == 403

    results = run_backfill()
    assert any(item["user_id"] == user_id for item in results)

    listing = client.get("/api/v1/customers", headers=headers)
    assert listing.status_code == 200, listing.text
    assert listing.json()["data"]["total"] == 1
    profile = listing.json()["data"]["items"][0]
    assert profile["account_user_id"] == user_id
    assert profile["customer_name"] == username
    assert client.get("/api/v1/orders", headers=headers).status_code == 200

    again = run_backfill()
    assert all(item["user_id"] != user_id for item in again)
