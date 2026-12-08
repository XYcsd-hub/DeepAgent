"""售后问题分析：订单 + 退款资格 + 物流/历史整合。"""

from fastapi.testclient import TestClient


def test_after_sales_analysis_combines_order_and_eligibility(
    client: TestClient, auth_headers: dict, seeded_order: dict
):
    response = client.post(
        f"/api/v1/orders/{seeded_order['id']}/after-sales-analysis",
        headers=auth_headers,
        json={"description": "收到商品有破损，想退货", "refund_reason": "quality"},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["order"]["id"] == seeded_order["id"]
    assert "eligibility" in data
    assert data["suggestions"]
    assert data["recommended_action"] in {"query", "refund", "ticket", "handoff"}
