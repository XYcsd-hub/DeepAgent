"""退款 / 投诉 / 工单接口测试（24 表结构）。

核心流程：
1. 准备客户与已支付订单（_create_customer / _create_paid_order）
构建售后测试数据
通过辅助函数调用 /api/v1/customers 与 /api/v1/orders 创建客户及已支付订单，供退款、投诉、工单用例复用。

2. 退款创建审批与拒绝（test_refund_create_and_approve / test_refund_reject_restores_order）
验证退款状态流转
先查询资格断言 eligible，再创建退款断言 pending、金额 100 与关联 payment_id；审批后断言退款与订单状态为 refunded 且重复申请 400；另一用例拒绝退款断言 refund_status=rejected 且订单恢复 paid。

3. 投诉分析与处理（test_complaint_flow）
验证投诉全流程
创建物流投诉断言 pending 与 complaint_type=logistics，调用 analyze 断言建议非空，handle 标记 resolved 后查询详情断言 resolution 与 resolved_at 写入。

4. 工单流转与日志统计（test_ticket_flow_and_logs）
验证工单操作闭环
创建工单断言 open，依次 assign、status=in_progress、close，查询统计 total≥1，并通过 db_session 断言 TicketLog 至少 4 条、TicketAssignment 恰为 1 条。

5. 客户售后权限隔离（test_customer_after_sales_permissions）
验证客户自助边界
注册并绑定客户 A 与另一个客户 B，A 可对自己的订单创建退款、创建自己的工单与投诉；对 B 的订单退款、审批退款、为 B 建工单、关闭工单均 403，冒充 B 创建投诉时 customer_id 被强制为 A。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database.postgres.models import TicketAssignment, TicketLog


def _create_customer(client: TestClient, headers: dict, **overrides) -> dict:
    suffix = uuid.uuid4().hex[:8]
    payload = {
        "customer_no": f"CUST-AS-{suffix}",
        "customer_name": f"售后客户{suffix}",
        "phone": "13300001234",
        "status": 1,
        **overrides,
    }
    response = client.post("/api/v1/customers", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _create_paid_order(client: TestClient, headers: dict, customer_id: int) -> dict:
    response = client.post(
        "/api/v1/orders",
        headers=headers,
        json={
            "customer_id": customer_id,
            "total_amount": 100.0,
            "order_status": "paid",
            "payment_status": "paid",
            "paid_amount": 100.0,
            "shipping_address": "浙江省杭州市西湖区 1 号",
            "items": [
                {"product_name": "售后商品", "quantity": 1, "unit_price": 100.0}
            ],
            "payment": {
                "payment_method": "wechat",
                "amount": 100.0,
                "payment_status": "paid",
            },
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_refund_create_and_approve(client: TestClient, auth_headers: dict) -> None:
    customer = _create_customer(client, auth_headers)
    order = _create_paid_order(client, auth_headers, customer["id"])

    eligibility = client.post(
        "/api/v1/refunds/eligibility",
        headers=auth_headers,
        json={"order_id": order["id"]},
    )
    assert eligibility.status_code == 200
    assert eligibility.json()["data"]["eligible"] is True

    created = client.post(
        "/api/v1/refunds",
        headers=auth_headers,
        json={
            "order_id": order["id"],
            "reason": "质量问题",
            "description": "外包装破损",
        },
    )
    assert created.status_code == 201, created.text
    refund = created.json()["data"]
    assert refund["refund_status"] == "pending"
    assert refund["refund_amount"] == 100.0
    assert "质量问题" in refund["refund_reason"]
    assert refund["payment_id"]

    approved = client.post(
        f"/api/v1/refunds/{refund['id']}/approve",
        headers=auth_headers,
        json={"remark": "同意退款"},
    )
    assert approved.status_code == 200, approved.text
    data = approved.json()["data"]
    assert data["refund_status"] == "approved"
    assert data["order_status"] == "refunded"

    duplicate = client.post(
        "/api/v1/refunds",
        headers=auth_headers,
        json={"order_id": order["id"], "reason": "再次申请"},
    )
    assert duplicate.status_code == 400

    listing = client.get("/api/v1/refunds", headers=auth_headers)
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] >= 1


def test_refund_reject_restores_order(client: TestClient, auth_headers: dict) -> None:
    customer = _create_customer(client, auth_headers)
    order = _create_paid_order(client, auth_headers, customer["id"])
    created = client.post(
        "/api/v1/refunds",
        headers=auth_headers,
        json={"order_id": order["id"], "reason": "不想要了"},
    )
    refund_id = created.json()["data"]["id"]

    rejected = client.post(
        f"/api/v1/refunds/{refund_id}/reject",
        headers=auth_headers,
        json={"remark": "不符合条件"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["refund_status"] == "rejected"
    assert rejected.json()["data"]["order_status"] == "paid"

    detail = client.get(f"/api/v1/orders/{order['id']}", headers=auth_headers)
    assert detail.json()["data"]["order_status"] == "paid"


def test_complaint_flow(client: TestClient, auth_headers: dict) -> None:
    customer = _create_customer(client, auth_headers)
    order = _create_paid_order(client, auth_headers, customer["id"])

    created = client.post(
        "/api/v1/complaints",
        headers=auth_headers,
        json={
            "customer_id": customer["id"],
            "order_id": order["id"],
            "complaint_content": "物流太慢，三天没有更新，非常失望",
            "severity": "high",
        },
    )
    assert created.status_code == 201, created.text
    complaint = created.json()["data"]
    assert complaint["status"] == "pending"
    assert complaint["complaint_type"] == "logistics"

    analyzed = client.post(
        f"/api/v1/complaints/{complaint['id']}/analyze", headers=auth_headers
    )
    assert analyzed.status_code == 200, analyzed.text
    analysis = analyzed.json()["data"]
    assert analysis["complaint_type"] == "logistics"
    assert analysis["suggestions"]

    handled = client.post(
        f"/api/v1/complaints/{complaint['id']}/handle",
        headers=auth_headers,
        json={"resolution": "已补偿优惠券", "status": "resolved"},
    )
    assert handled.status_code == 200, handled.text
    assert handled.json()["data"]["status"] == "resolved"

    detail = client.get(
        f"/api/v1/complaints/{complaint['id']}", headers=auth_headers
    )
    assert detail.json()["data"]["resolution"] == "已补偿优惠券"
    assert detail.json()["data"]["resolved_at"]


def test_ticket_flow_and_logs(
    client: TestClient, auth_headers: dict, db_session
) -> None:
    customer = _create_customer(client, auth_headers)
    order = _create_paid_order(client, auth_headers, customer["id"])

    created = client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json={
            "title": "物流异常跟进",
            "description": "客户反馈物流停滞",
            "ticket_type": "logistics",
            "priority": "high",
            "source": "manual",
            "customer_id": customer["id"],
            "order_id": order["id"],
        },
    )
    assert created.status_code == 201, created.text
    ticket = created.json()["data"]
    assert ticket["ticket_type"] == "logistics"
    assert ticket["status"] == "open"

    assigned = client.post(
        f"/api/v1/tickets/{ticket['id']}/assign",
        headers=auth_headers,
        json={"assignee_id": 1, "assign_reason": "转人工"},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["data"]["status"] == "assigned"

    moved = client.post(
        f"/api/v1/tickets/{ticket['id']}/status",
        headers=auth_headers,
        json={"status": "in_progress", "remark": "开始处理"},
    )
    assert moved.status_code == 200, moved.text

    closed = client.post(
        f"/api/v1/tickets/{ticket['id']}/close",
        headers=auth_headers,
        json={"resolution": "已联系物流", "remark": "闭环"},
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["data"]["status"] == "closed"

    stats = client.get("/api/v1/tickets/stats/overview", headers=auth_headers)
    assert stats.status_code == 200
    assert stats.json()["data"]["total"] >= 1

    log_count = db_session.execute(
        select(func.count(TicketLog.id)).where(TicketLog.ticket_id == ticket["id"])
    ).scalar_one()
    assignment_count = db_session.execute(
        select(func.count(TicketAssignment.id)).where(
            TicketAssignment.ticket_id == ticket["id"]
        )
    ).scalar_one()
    assert log_count >= 4
    assert assignment_count == 1


def test_customer_after_sales_permissions(
    client: TestClient, auth_headers: dict, customer_for_user
) -> None:
    suffix = uuid.uuid4().hex[:8]

    def register(name: str) -> tuple[int, str]:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "username": f"as_{name}_{suffix}",
                "email": f"as_{name}_{suffix}@example.com",
                "password": "customer123",
            },
        )
        data = response.json()["data"]
        return data["user"]["id"], data["access_token"]

    user_a, token_a = register("a")
    customer_a = customer_for_user(user_a)
    order_a = _create_paid_order(client, auth_headers, customer_a["id"])
    customer_b = _create_customer(client, auth_headers)
    order_b = _create_paid_order(client, auth_headers, customer_b["id"])
    headers_a = {"Authorization": f"Bearer {token_a}"}

    own_refund = client.post(
        "/api/v1/refunds",
        headers=headers_a,
        json={"order_id": order_a["id"], "reason": "自己的订单"},
    )
    assert own_refund.status_code == 201, own_refund.text
    other_refund = client.post(
        "/api/v1/refunds",
        headers=headers_a,
        json={"order_id": order_b["id"], "reason": "别人的订单"},
    )
    assert other_refund.status_code == 403

    approve = client.post(
        f"/api/v1/refunds/{own_refund.json()['data']['id']}/approve",
        headers=headers_a,
        json={},
    )
    assert approve.status_code == 403

    own_ticket = client.post(
        "/api/v1/tickets",
        headers=headers_a,
        json={
            "title": "自己的工单",
            "description": "客户自己创建",
            "customer_id": customer_a["id"],
        },
    )
    assert own_ticket.status_code == 201, own_ticket.text
    other_ticket = client.post(
        "/api/v1/tickets",
        headers=headers_a,
        json={
            "title": "别人的工单",
            "description": "越权",
            "customer_id": customer_b["id"],
        },
    )
    assert other_ticket.status_code == 403

    close = client.post(
        f"/api/v1/tickets/{own_ticket.json()['data']['id']}/close",
        headers=headers_a,
        json={"resolution": "越权关闭"},
    )
    assert close.status_code == 403

    complaint = client.post(
        "/api/v1/complaints",
        headers=headers_a,
        json={"customer_id": customer_a["id"], "complaint_content": "客户自助投诉"},
    )
    assert complaint.status_code == 201, complaint.text

    spoofed = client.post(
        "/api/v1/complaints",
        headers=headers_a,
        json={"customer_id": customer_b["id"], "complaint_content": "试图冒充他人"},
    )
    assert spoofed.status_code == 201, spoofed.text
    assert spoofed.json()["data"]["customer_id"] == customer_a["id"]
