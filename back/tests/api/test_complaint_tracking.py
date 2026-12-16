"""投诉自助创建、跟踪与处理方案。

核心流程：
1. 客户自助创建投诉（test_customer_can_create_complaint）
忽略伪造 customer_id
使用 customer_headers 和 seeded_customer 夹具 POST /api/v1/complaints，请求体刻意传入 customer_id=999999，断言 201 且返回 customer_id 为当前登录客户 id。

2. 关联工单并跟踪（test_complaint_tracking_returns_ticket_progress）
验证进度与日志
通过认证头创建投诉与对应工单，GET /api/v1/complaints/{id}/tracking，断言返回的 ticket.id 匹配、logs 非空且 progress.status 属于 open/assigned/in_progress。

3. 生成投诉处理方案（test_generate_complaint_solution）
验证建议输出
创建投诉后 POST /api/v1/complaints/{id}/solution，断言 200 且 data.suggestions 非空。"""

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
