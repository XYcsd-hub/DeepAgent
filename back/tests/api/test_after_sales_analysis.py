"""售后问题分析：订单 + 退款资格 + 物流/历史整合。

核心流程：
1. 准备订单夹具（seeded_order）
提供待分析订单
pytest 通过 seeded_order 夹具预先创建订单数据，并注入 client 与 auth_headers 认证头。

2. 调用售后分析接口（test_after_sales_analysis_combines_order_and_eligibility）
提交破损退货诉求
携带认证头 POST /api/v1/orders/{id}/after-sales-analysis，传入描述“收到商品有破损，想退货”与 refund_reason=quality，断言响应 200。

3. 校验整合结果（test_after_sales_analysis_combines_order_and_eligibility）
验证订单资格与建议
断言 data.order.id 与夹具订单一致，包含 eligibility 字段，suggestions 非空且 recommended_action 属于 query/refund/ticket/handoff。"""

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
