"""工单生命周期：自动分类、处理日志、升级。

核心流程：
1. 工单自动分类与日志（test_ticket_auto_classify_and_logs）
验证自动分类与创建日志
使用 _ticket_payload 构造物流问题工单 POST /api/v1/tickets，断言 201 且 ticket_type=logistics，GET 工单 logs 断言首条 operation_type=create。

2. 工单升级（test_ticket_escalate）
验证升级状态与日志
创建 other 类型工单后 POST /tickets/{id}/escalate 传入原因与 priority=high，断言 200、status=escalated，查询日志断言存在 escalate 记录。

3. 添加处理备注（test_ticket_add_note）
验证备注日志
创建工单后 POST /tickets/{id}/logs 提交 operation_content，断言 201 且返回 operation_type=note。"""

from fastapi.testclient import TestClient


def _ticket_payload(customer_id: int, **overrides):
    return {
        "title": "物流三天未更新",
        "description": "包裹一直停在杭州，要求尽快处理",
        "customer_id": customer_id,
        "priority": "normal",
        **overrides,
    }


def test_ticket_auto_classify_and_logs(
    client: TestClient, auth_headers: dict, seeded_customer: dict
):
    created = client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=_ticket_payload(seeded_customer["id"]),
    )
    assert created.status_code == 201, created.text
    ticket = created.json()["data"]
    assert ticket["ticket_type"] == "logistics"

    logs = client.get(f"/api/v1/tickets/{ticket['id']}/logs", headers=auth_headers)
    assert logs.status_code == 200
    assert logs.json()["data"][0]["operation_type"] == "create"


def test_ticket_escalate(
    client: TestClient, auth_headers: dict, seeded_customer: dict
):
    ticket = client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=_ticket_payload(seeded_customer["id"], ticket_type="other"),
    ).json()["data"]
    response = client.post(
        f"/api/v1/tickets/{ticket['id']}/escalate",
        headers=auth_headers,
        json={"reason": "客户情绪激烈，需主管介入", "priority": "high"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "escalated"
    logs = client.get(
        f"/api/v1/tickets/{ticket['id']}/logs", headers=auth_headers
    ).json()["data"]
    assert any(item["operation_type"] == "escalate" for item in logs)


def test_ticket_add_note(
    client: TestClient, auth_headers: dict, seeded_customer: dict
):
    ticket = client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json=_ticket_payload(seeded_customer["id"]),
    ).json()["data"]
    response = client.post(
        f"/api/v1/tickets/{ticket['id']}/logs",
        headers=auth_headers,
        json={"operation_content": "已联系承运商，等待回复"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["data"]["operation_type"] == "note"
