"""投诉自助创建、跟踪与处理方案。"""

from fastapi.testclient import TestClient


def test_customer_can_create_complaint(
    client: TestClient, customer_headers: dict, seeded_customer: dict
):
    response = client.post(
        "/api/v1/complaints",
        headers=customer_headers,
        json={
            "customer_id": 999999,  # 必须被忽略/拒绝
            "complaint_content": "配送员态度很差，要求处理",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["data"]["customer_id"] == seeded_customer["id"]


def test_complaint_tracking_returns_ticket_progress(
    client: TestClient, auth_headers: dict, seeded_customer: dict
):
    complaint = client.post(
        "/api/v1/complaints",
        headers=auth_headers,
        json={"customer_id": seeded_customer["id"], "complaint_content": "物流一直不更新"},
    ).json()["data"]
    ticket = client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json={"customer_id": seeded_customer["id"], "complaint_id": complaint["id"]},
    ).json()["data"]
    response = client.get(
        f"/api/v1/complaints/{complaint['id']}/tracking", headers=auth_headers
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["ticket"]["id"] == ticket["id"]
    assert data["logs"]
    assert data["progress"]["status"] in {"open", "assigned", "in_progress"}


def test_generate_complaint_solution(
    client: TestClient, auth_headers: dict, seeded_customer: dict
):
    complaint = client.post(
        "/api/v1/complaints",
        headers=auth_headers,
        json={"customer_id": seeded_customer["id"], "complaint_content": "退款迟迟不到账"},
    ).json()["data"]
    response = client.post(
        f"/api/v1/complaints/{complaint['id']}/solution", headers=auth_headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["suggestions"]
