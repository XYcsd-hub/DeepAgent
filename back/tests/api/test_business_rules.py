"""业务规则测试：客户历史、订单状态校验、退款原因与 demo 回退开关。

核心流程：
1. 客户历史聚合（test_customer_history_includes_conversations）
验证会话与消息归档
携带认证头 GET /api/v1/customers/{id}/history，使用 seeded_customer_with_conversation 夹具，断言 conversations 与 messages 非空，session_id 以 pytest-conv- 开头且首条消息内容匹配。

2. 已发货订单修改校验（test_update_shipped_order_rejects_amount_change / test_update_shipped_order_allows_remark）
验证状态约束
对 seeded_shipped_order 发送 PUT 修改 total_amount 断言 400 且提示“仅允许修改备注”，再仅修改 remark 断言 200 且值生效。

3. 退款资格规则（test_refund_eligibility_accepts_quality_reason / test_refund_eligibility_rejects_expired_without_quality_reason）
验证超期与质量问题
对签收 8 天的订单以 reason=quality 调用 /refunds/eligibility 断言 eligible 为 True、suggested_amount=199.0 且原因含“质量问题”；不带原因再次调用断言 eligible 为 False 且原因含“超过”。

4. demo 回退开关（test_demo_disabled_returns_not_found）
验证关闭 demo 数据后的查询失败
monkeypatch 将 settings.allow_demo_data 设为 False，以 admin 执行 get_order 查询不存在订单号，断言 success 为 False 且错误含“不存在”。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_customer_history_includes_conversations(
    client: TestClient,
    auth_headers: dict,
    seeded_customer_with_conversation: dict,
) -> None:
    response = client.get(
        f"/api/v1/customers/{seeded_customer_with_conversation['id']}/history",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert "conversations" in data
    assert data["conversations"]
    assert data["conversations"][0]["session_id"].startswith("pytest-conv-")
    assert "messages" in data
    assert data["messages"]
    assert data["messages"][0]["content"] == "我的订单什么时候到？"


def test_update_shipped_order_rejects_amount_change(
    client: TestClient,
    auth_headers: dict,
    seeded_shipped_order: dict,
) -> None:
    response = client.put(
        f"/api/v1/orders/{seeded_shipped_order['id']}",
        headers=auth_headers,
        json={"total_amount": 1.0},
    )
    assert response.status_code == 400, response.text
    assert "仅允许修改备注" in response.json()["message"]


def test_update_shipped_order_allows_remark(
    client: TestClient,
    auth_headers: dict,
    seeded_shipped_order: dict,
) -> None:
    response = client.put(
        f"/api/v1/orders/{seeded_shipped_order['id']}",
        headers=auth_headers,
        json={"remark": "客户要求放快递柜"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["remark"] == "客户要求放快递柜"


def test_refund_eligibility_accepts_quality_reason(
    client: TestClient,
    auth_headers: dict,
    seeded_delivered_order_8_days: dict,
) -> None:
    response = client.post(
        "/api/v1/refunds/eligibility",
        headers=auth_headers,
        json={
            "order_id": seeded_delivered_order_8_days["id"],
            "reason": "quality",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["eligible"] is True
    assert data["suggested_amount"] == 199.0
    assert any("质量问题" in item for item in data["reasons"])


def test_refund_eligibility_rejects_expired_without_quality_reason(
    client: TestClient,
    auth_headers: dict,
    seeded_delivered_order_8_days: dict,
) -> None:
    response = client.post(
        "/api/v1/refunds/eligibility",
        headers=auth_headers,
        json={"order_id": seeded_delivered_order_8_days["id"]},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["eligible"] is False
    assert any("超过" in item for item in data["reasons"])


def test_demo_disabled_returns_not_found(monkeypatch) -> None:
    from app.core.config import settings
    from app.harness.tool_manager.tool_manager import tool_manager

    monkeypatch.setattr(settings, "allow_demo_data", False)
    result = tool_manager.execute(
        "get_order", {"order_no": "ORD_NOT_EXIST_DEMO"}, role="admin"
    )
    assert result["success"] is False
    assert "不存在" in str(result.get("error"))
