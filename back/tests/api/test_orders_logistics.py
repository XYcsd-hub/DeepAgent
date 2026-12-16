"""订单 / 支付 / 物流接口测试（24 表结构）。

核心流程：
1. 创建带明细与支付的订单（test_create_order_with_items_and_payment）
验证订单创建与查询
创建客户后 POST /orders 传入两件商品与支付信息，断言状态、金额、明细小计与 payments；再按订单号查询列表、详情及 timeline 断言数据一致。

2. 更新与取消订单（test_update_and_cancel_order）
验证订单修改流转
创建订单后 PUT /orders/{id} 修改状态、地址与商品明细，断言小计更新为 30.0，随后 POST /orders/{id}/cancel 断言状态变为 cancelled。

3. 物流列表追踪与异常上报（test_logistics_list_track_and_report）
验证物流操作
创建订单并通过 LogisticsService.create_logistics 生成在途物流，查询列表、详情与按单号追踪断言 events 非空，再 report-issue 上报 delay 断言 shipping_status=delayed 且 is_abnormal 为 True。

4. 订单与物流数据隔离（test_order_and_logistics_data_isolation）
验证客户数据隔离
注册并绑定两个客户账号，以 A 的 token 查询订单列表只能看到自己的订单，访问 B 的订单返回 403，物流列表为空且追踪 B 的物流单号返回 403。

5. 客户只读限制（test_customer_cannot_write_orders_or_logistics）
验证客户写操作被拒
注册 customer 账号并以管理员先建好客户、订单与物流，再以客户 token 调用创建订单、取消订单与上报物流异常，断言均返回 403。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.database.postgres.connection import session_scope
from app.schemas.logistics import LogisticsCreate
from app.services.logistics_service import LogisticsService


def _create_customer(client: TestClient, headers: dict, **overrides) -> dict:
    suffix = uuid.uuid4().hex[:8]
    payload = {
        "customer_no": f"CUST-ORD-{suffix}",
        "customer_name": f"订单客户{suffix}",
        "phone": "13500001234",
        "status": 1,
        **overrides,
    }
    response = client.post("/api/v1/customers", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _order_payload(customer_id: int) -> dict:
    return {
        "customer_id": customer_id,
        "total_amount": 199.0,
        "discount_amount": 0,
        "order_status": "pending_payment",
        "payment_status": "paid",
        "shipping_address": "浙江省杭州市西湖区文三路 100 号",
        "remark": "pytest 订单",
        "items": [
            {
                "product_name": "测试商品A",
                "product_code": "SKU-A",
                "quantity": 2,
                "unit_price": 50.0,
            },
            {
                "product_name": "测试商品B",
                "quantity": 1,
                "unit_price": 99.0,
                "subtotal": 99.0,
            },
        ],
        "payment": {
            "payment_method": "wechat",
            "amount": 199.0,
            "payment_status": "paid",
            "transaction_no": f"WX-{uuid.uuid4().hex[:8]}",
        },
    }


def _create_order(client: TestClient, headers: dict, customer_id: int) -> dict:
    response = client.post(
        "/api/v1/orders", headers=headers, json=_order_payload(customer_id)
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
                shipping_address="浙江省杭州市西湖区",
                tracking_info={
                    "events": [
                        {
                            "time": "2026-12-03T10:00:00+00:00",
                            "location": "杭州市",
                            "description": "已揽收",
                        }
                    ],
                    "current_location": "杭州转运中心",
                },
            )
        )
        return {
            "id": logistics.id,
            "logistics_no": logistics.logistics_no,
        }


def test_create_order_with_items_and_payment(
    client: TestClient, auth_headers: dict
) -> None:
    customer = _create_customer(client, auth_headers)
    order = _create_order(client, auth_headers, customer["id"])

    assert order["order_status"] == "pending_payment"
    assert order["payment_status"] == "paid"
    assert order["total_amount"] == 199.0
    assert len(order["items"]) == 2
    assert order["items"][0]["subtotal"] == 100.0
    assert len(order["payments"]) == 1
    assert order["payments"][0]["payment_method"] == "wechat"

    listing = client.get(
        "/api/v1/orders", headers=auth_headers, params={"keyword": order["order_no"]}
    )
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] == 1

    detail = client.get(f"/api/v1/orders/{order['id']}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["items"][1]["product_name"] == "测试商品B"

    timeline = client.get(
        f"/api/v1/orders/{order['id']}/timeline", headers=auth_headers
    )
    assert timeline.status_code == 200
    assert timeline.json()["data"]["current_status"] == "pending_payment"


def test_update_and_cancel_order(client: TestClient, auth_headers: dict) -> None:
    customer = _create_customer(client, auth_headers)
    order = _create_order(client, auth_headers, customer["id"])

    updated = client.put(
        f"/api/v1/orders/{order['id']}",
        headers=auth_headers,
        json={
            "order_status": "paid",
            "shipping_address": "上海市浦东新区世纪大道 1 号",
            "items": [
                {
                    "product_name": "替换商品",
                    "product_code": "SKU-NEW",
                    "quantity": 3,
                    "unit_price": 10.0,
                }
            ],
        },
    )
    assert updated.status_code == 200, updated.text
    data = updated.json()["data"]
    assert data["order_status"] == "paid"
    assert data["shipping_address"].startswith("上海市")
    assert len(data["items"]) == 1
    assert data["items"][0]["subtotal"] == 30.0

    cancelled = client.post(
        f"/api/v1/orders/{order['id']}/cancel",
        headers=auth_headers,
        json={"reason": "测试取消"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["order_status"] == "cancelled"


def test_logistics_list_track_and_report(
    client: TestClient, auth_headers: dict
) -> None:
    customer = _create_customer(client, auth_headers)
    order = _create_order(client, auth_headers, customer["id"])
    logistics = _create_logistics(order["id"])

    listing = client.get(
        "/api/v1/logistics", headers=auth_headers, params={"keyword": order["order_no"]}
    )
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] == 1

    detail = client.get(
        f"/api/v1/logistics/{logistics['id']}", headers=auth_headers
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["logistics_no"] == logistics["logistics_no"]

    track = client.get(
        f"/api/v1/logistics/track/{logistics['logistics_no']}", headers=auth_headers
    )
    assert track.status_code == 200
    assert track.json()["data"]["shipping_status"] == "in_transit"
    assert track.json()["data"]["events"]

    reported = client.post(
        f"/api/v1/logistics/{logistics['id']}/report-issue",
        headers=auth_headers,
        json={"issue_type": "delay", "description": "延误一天", "location": "杭州转运中心"},
    )
    assert reported.status_code == 200, reported.text
    data = reported.json()["data"]
    assert data["shipping_status"] == "delayed"
    assert data["is_abnormal"] is True
    assert data["tracking_info"]["is_abnormal"] is True


def test_order_and_logistics_data_isolation(
    client: TestClient, auth_headers: dict, customer_for_user
) -> None:
    suffix = uuid.uuid4().hex[:8]

    def register(name: str) -> tuple[int, str]:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "username": f"ord_{name}_{suffix}",
                "email": f"ord_{name}_{suffix}@example.com",
                "password": "customer123",
            },
        )
        assert response.status_code in (200, 201), response.text
        data = response.json()["data"]
        return data["user"]["id"], data["access_token"]

    user_a, token_a = register("a")
    user_b, _ = register("b")
    customer_a = customer_for_user(user_a)
    customer_b = customer_for_user(user_b)
    order_a = _create_order(client, auth_headers, customer_a["id"])
    order_b = _create_order(client, auth_headers, customer_b["id"])
    logistics_b = _create_logistics(order_b["id"])

    headers_a = {"Authorization": f"Bearer {token_a}"}
    listing = client.get("/api/v1/orders", headers=headers_a)
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] == 1
    assert listing.json()["data"]["items"][0]["id"] == order_a["id"]

    own = client.get(f"/api/v1/orders/{order_a['id']}", headers=headers_a)
    assert own.status_code == 200
    other = client.get(f"/api/v1/orders/{order_b['id']}", headers=headers_a)
    assert other.status_code == 403

    logistics_list = client.get("/api/v1/logistics", headers=headers_a)
    assert logistics_list.status_code == 200
    assert logistics_list.json()["data"]["total"] == 0

    track_other = client.get(
        f"/api/v1/logistics/track/{logistics_b['logistics_no']}", headers=headers_a
    )
    assert track_other.status_code == 403


def test_customer_cannot_write_orders_or_logistics(
    client: TestClient, auth_headers: dict
) -> None:
    suffix = uuid.uuid4().hex[:8]
    register = client.post(
        "/api/v1/auth/register",
        json={
            "username": f"ord_ro_{suffix}",
            "email": f"ord_ro_{suffix}@example.com",
            "password": "customer123",
        },
    )
    token = register.json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    customer = _create_customer(client, auth_headers)
    order = _create_order(client, auth_headers, customer["id"])
    logistics = _create_logistics(order["id"])

    create = client.post(
        "/api/v1/orders", headers=headers, json=_order_payload(customer["id"])
    )
    assert create.status_code == 403
    cancel = client.post(
        f"/api/v1/orders/{order['id']}/cancel", headers=headers, json={}
    )
    assert cancel.status_code == 403
    report = client.post(
        f"/api/v1/logistics/{logistics['id']}/report-issue",
        headers=headers,
        json={"issue_type": "delay", "description": "x"},
    )
    assert report.status_code == 403
