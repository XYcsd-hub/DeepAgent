"""跨模块 E2E：客户 → 订单 → 物流 → 退款 → 投诉 → 工单 → 知识库 → 对话。

核心流程：
1. 搭建业务数据（test_full_business_flow）
创建客户订单物流
使用唯一后缀经接口创建客户与已支付订单，并通过 LogisticsService.create_logistics 创建在途物流记录。

2. 物流追踪与智能对话（test_full_business_flow）
验证查询聚合
GET /api/v1/logistics/track/{logistics_no} 断言 order_id 匹配，POST /api/v1/chat/completions 询问订单状态断言返回 answer。

3. 退款申请与审批（test_full_business_flow）
跑通退款流程
调用 /refunds/eligibility 断言 eligible 为 True，创建退款断言 pending，再调用 approve 断言退款状态为 approved。

4. 投诉处理与工单闭环（test_full_business_flow）
跑通售后工单
创建投诉并调用 analyze 断言有建议，handle 标记 resolved；再创建关联投诉的工单，依次 assign、status=in_progress、close 断言最终 closed。

5. 知识库维护（test_full_business_flow）
验证知识入库更新删除
POST /knowledge/documents/text 入库文档，调用 /knowledge/search 断言命中，PUT 更新内容断言 version=2，最后 DELETE 删除。

6. 客户历史汇总（test_full_business_flow）
验证全链路数据归档
GET /api/v1/customers/{id}/history，断言返回的 orders、refunds、complaints、tickets 均非空。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.database.postgres.connection import session_scope
from app.schemas.logistics import LogisticsCreate
from app.services.logistics_service import LogisticsService


def _create_customer(client: TestClient, headers: dict, suffix: str) -> dict:
    response = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "customer_no": f"CUST-E2E-{suffix}",
            "customer_name": f"E2E 客户 {suffix}",
            "phone": "13600001234",
            "email": f"e2e_{suffix}@example.com",
            "status": 1,
            "membership_level": "gold",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _create_order(client: TestClient, headers: dict, customer_id: int) -> dict:
    response = client.post(
        "/api/v1/orders",
        headers=headers,
        json={
            "customer_id": customer_id,
            "total_amount": 299.0,
            "discount_amount": 0,
            "order_status": "paid",
            "payment_status": "paid",
            "shipping_address": "上海市浦东新区 E2E 路 1 号",
            "remark": "E2E 全流程订单",
            "items": [
                {
                    "product_name": "E2E 商品",
                    "product_code": "E2E-SKU",
                    "quantity": 1,
                    "unit_price": 299.0,
                }
            ],
            "payment": {
                "payment_method": "alipay",
                "amount": 299.0,
                "payment_status": "paid",
            },
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _create_logistics(order_id: int) -> dict:
    with session_scope() as session:
        logistics = LogisticsService(session).create_logistics(
            LogisticsCreate(
                order_id=order_id,
                carrier="顺丰速运",
                shipping_status="in_transit",
                shipping_address="上海市浦东新区 E2E 路 1 号",
                tracking_info={
                    "events": [
                        {
                            "time": "2026-12-04T09:00:00+00:00",
                            "location": "上海",
                            "description": "已揽收",
                        }
                    ],
                    "current_location": "上海分拨中心",
                },
            )
        )
        return {
            "logistics_id": logistics.id,
            "logistics_no": logistics.logistics_no,
        }


def test_full_business_flow(
    client: TestClient, auth_headers: dict
) -> None:
    suffix = uuid.uuid4().hex[:8]

    customer = _create_customer(client, auth_headers, suffix)
    order = _create_order(client, auth_headers, customer["id"])
    logistics = _create_logistics(order["id"])

    tracking = client.get(
        f"/api/v1/logistics/track/{logistics['logistics_no']}",
        headers=auth_headers,
    )
    assert tracking.status_code == 200, tracking.text
    assert tracking.json()["data"]["order_id"] == order["id"]

    chat = client.post(
        "/api/v1/chat/completions",
        headers=auth_headers,
        json={
            "message": f"帮我查一下订单 {order['order_no']} 的状态",
            "customer_id": customer["id"],
        },
    )
    assert chat.status_code == 200, chat.text
    assert chat.json()["data"].get("answer")

    eligibility = client.post(
        "/api/v1/refunds/eligibility",
        headers=auth_headers,
        json={"order_id": order["id"]},
    )
    assert eligibility.status_code == 200, eligibility.text
    assert eligibility.json()["data"]["eligible"] is True

    refund = client.post(
        "/api/v1/refunds",
        headers=auth_headers,
        json={"order_id": order["id"], "reason": "E2E 质量问题退款"},
    )
    assert refund.status_code == 201, refund.text
    refund_data = refund.json()["data"]
    assert refund_data["refund_status"] == "pending"

    approved = client.post(
        f"/api/v1/refunds/{refund_data['id']}/approve",
        headers=auth_headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["refund_status"] == "approved"

    complaint = client.post(
        "/api/v1/complaints",
        headers=auth_headers,
        json={
            "customer_id": customer["id"],
            "order_id": order["id"],
            "complaint_content": "E2E 测试：商品质量问题，要求处理并补偿。",
        },
    )
    assert complaint.status_code == 201, complaint.text
    complaint_data = complaint.json()["data"]

    analyzed = client.post(
        f"/api/v1/complaints/{complaint_data['id']}/analyze",
        headers=auth_headers,
    )
    assert analyzed.status_code == 200, analyzed.text
    assert analyzed.json()["data"]["suggestions"]

    handled = client.post(
        f"/api/v1/complaints/{complaint_data['id']}/handle",
        headers=auth_headers,
        json={"resolution": "已退款并补偿优惠券", "status": "resolved"},
    )
    assert handled.status_code == 200, handled.text
    assert handled.json()["data"]["status"] == "resolved"

    ticket = client.post(
        "/api/v1/tickets",
        headers=auth_headers,
        json={
            "customer_id": customer["id"],
            "complaint_id": complaint_data["id"],
            "source": "complaint",
        },
    )
    assert ticket.status_code == 201, ticket.text
    ticket_data = ticket.json()["data"]
    assert ticket_data["status"] == "open"
    assert ticket_data["source"] == "complaint"

    assigned = client.post(
        f"/api/v1/tickets/{ticket_data['id']}/assign",
        headers=auth_headers,
        json={"assignee_id": 1, "assign_reason": "E2E 分配"},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["data"]["status"] == "assigned"

    in_progress = client.post(
        f"/api/v1/tickets/{ticket_data['id']}/status",
        headers=auth_headers,
        json={"status": "in_progress", "remark": "E2E 开始处理"},
    )
    assert in_progress.status_code == 200, in_progress.text

    closed = client.post(
        f"/api/v1/tickets/{ticket_data['id']}/close",
        headers=auth_headers,
        json={"resolution": "E2E 处理完成"},
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["data"]["status"] == "closed"

    knowledge_title = f"E2E 知识-{suffix}"
    ingested = client.post(
        "/api/v1/knowledge/documents/text",
        headers=auth_headers,
        json={
            "title": knowledge_title,
            "content": f"E2E 退款政策 {suffix}：质量问题签收后 7 天内可退。",
            "metadata": {"category": "售后"},
        },
    )
    assert ingested.status_code == 200, ingested.text
    doc_id = ingested.json()["data"]["document_id"]

    search = client.post(
        "/api/v1/knowledge/search",
        headers=auth_headers,
        json={"query": f"E2E 退款政策 {suffix}", "top_k": 5},
    )
    assert search.status_code == 200, search.text
    assert search.json()["data"]["items"]

    updated = client.put(
        f"/api/v1/knowledge/documents/{doc_id}",
        headers=auth_headers,
        json={"content": f"E2E 更新后的政策 {suffix}：15 天内可换货。"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["document"]["version"] == 2

    history = client.get(
        f"/api/v1/customers/{customer['id']}/history", headers=auth_headers
    )
    assert history.status_code == 200, history.text
    history_data = history.json()["data"]
    assert history_data["orders"]
    assert history_data["refunds"]
    assert history_data["complaints"]
    assert history_data["tickets"]

    deleted = client.delete(
        f"/api/v1/knowledge/documents/{doc_id}", headers=auth_headers
    )
    assert deleted.status_code == 200, deleted.text
