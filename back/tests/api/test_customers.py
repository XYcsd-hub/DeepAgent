"""客户管理接口测试（customers + customer_memberships）。"""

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


def test_customer_data_isolation(client: TestClient, auth_headers: dict) -> None:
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

    customer_a = client.post(
        "/api/v1/customers",
        headers=auth_headers,
        json=_payload(f"{suffix}a", account_user_id=user_a),
    )
    customer_b = client.post(
        "/api/v1/customers",
        headers=auth_headers,
        json=_payload(f"{suffix}b", account_user_id=user_b),
    )
    assert customer_a.status_code == 201, customer_a.text
    assert customer_b.status_code == 201, customer_b.text
    id_a = customer_a.json()["data"]["id"]
    id_b = customer_b.json()["data"]["id"]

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
