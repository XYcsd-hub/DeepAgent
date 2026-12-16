"""业务接口信封冒烟测试（详细行为见各业务模块测试文件）。

核心流程：
1. 列表接口信封遍历（test_business_list_endpoints_envelope）
验证业务列表信封
携带认证头依次 GET customers/orders/logistics/refunds/complaints/tickets，断言每个响应 200、code=0 且 data 包含 items。

2. 工单统计接口（test_ticket_stats_and_refund_eligibility_endpoints）
验证统计返回
携带认证头 GET /api/v1/tickets/stats/overview，断言 200 且 data 包含 total。

3. 退款资格接口（test_ticket_stats_and_refund_eligibility_endpoints）
验证资格校验返回
先查询订单列表，若有订单则取首条 id POST /api/v1/refunds/eligibility，断言 200 且 data 包含 eligible。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_business_list_endpoints_envelope(
    client: TestClient, auth_headers: dict
) -> None:
    for path in (
        "/api/v1/customers",
        "/api/v1/orders",
        "/api/v1/logistics",
        "/api/v1/refunds",
        "/api/v1/complaints",
        "/api/v1/tickets",
    ):
        response = client.get(path, headers=auth_headers)
        assert response.status_code == 200, f"{path}: {response.text}"
        body = response.json()
        assert body.get("code") == 0, f"{path}: {body}"
        assert "items" in body["data"], f"{path}: {body}"


def test_ticket_stats_and_refund_eligibility_endpoints(
    client: TestClient, auth_headers: dict
) -> None:
    stats = client.get("/api/v1/tickets/stats/overview", headers=auth_headers)
    assert stats.status_code == 200
    assert "total" in stats.json()["data"]

    listing = client.get("/api/v1/orders", headers=auth_headers).json()["data"]
    if listing["items"]:
        order_id = listing["items"][0]["id"]
        eligibility = client.post(
            "/api/v1/refunds/eligibility",
            headers=auth_headers,
            json={"order_id": order_id},
        )
        assert eligibility.status_code == 200, eligibility.text
        assert "eligible" in eligibility.json()["data"]
