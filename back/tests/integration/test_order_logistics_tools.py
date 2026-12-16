"""订单 / 物流工具集成测试（24 表结构）。

核心流程：
1. 准备订单与物流数据（_seed_order）
创建客户、订单与物流记录
通过 OrderService 与 LogisticsService 写入待支付订单及在途物流，返回订单号、物流单号与物流 ID。

2. 客户范围校验（test_tools_enforce_customer_scope）
验证工具按客户过滤
查询订单所属客户并创建其他客户，断言 get_order 与 get_tracking_info 在他人 customer_id 下返回 found=False。

3. 订单查询（test_get_order_tool）
验证订单详情读取
调用 get_order 断言 found、source=database、状态、商品小计、支付方式、收货地址与关联物流。

4. 订单修改与取消（test_modify_and_cancel_order_tools）
验证地址修改与取消流程
先 modify_order 修改收货地址，再 cancel_order 取消订单，最后 get_order 断言状态为 cancelled 且备注含取消原因。

5. 物流查询与异常上报（test_logistics_tools）
验证物流轨迹与异常标记
调用 get_tracking_info 读取轨迹，再 report_logistics_issue 上报破损，断言状态变为 delayed、is_abnormal 为真且新增异常事件。
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Customer, Order
from app.schemas.logistics import LogisticsCreate
from app.schemas.order import OrderCreate, OrderItemCreate, PaymentCreate
from app.services.logistics_service import LogisticsService
from app.services.order_service import OrderService
from app.tools.logistics.get_tracking_info import get_tracking_info
from app.tools.logistics.report_logistics_issue import report_logistics_issue
from app.tools.order.cancel_order import cancel_order
from app.tools.order.get_order import get_order
from app.tools.order.modify_order import modify_order


def _seed_order() -> tuple[str, str, int]:
    suffix = uuid.uuid4().hex[:8]
    with session_scope() as session:
        customer = Customer(
            customer_no=f"CUST-TOOL-ORD-{suffix}",
            customer_name="工具订单客户",
            phone="13400001111",
            status=1,
        )
        session.add(customer)
        session.flush()
        customer_id = customer.id

        order = OrderService(session).create_order(
            OrderCreate(
                customer_id=customer_id,
                total_amount=120.0,
                discount_amount=20.0,
                order_status="pending_payment",
                payment_status="paid",
                shipping_address="北京市朝阳区测试路 1 号",
                remark="工具测试订单",
                items=[
                    OrderItemCreate(
                        product_name="工具商品",
                        product_code="SKU-TOOL",
                        quantity=2,
                        unit_price=60.0,
                    )
                ],
                payment=PaymentCreate(
                    payment_method="alipay",
                    amount=100.0,
                    payment_status="paid",
                ),
            )
        )
        logistics = LogisticsService(session).create_logistics(
            LogisticsCreate(
                order_id=order.id,
                carrier="京东物流",
                shipping_status="in_transit",
                shipping_address="北京市朝阳区测试路 1 号",
                tracking_info={
                    "events": [
                        {
                            "time": "2026-12-03T09:00:00+00:00",
                            "location": "北京",
                            "description": "已揽收",
                        }
                    ],
                    "current_location": "北京分拣中心",
                },
            )
        )
        return order.order_no, logistics.logistics_no, logistics.id


def test_tools_enforce_customer_scope() -> None:
    """订单/物流工具在传入 customer_id 时必须过滤到该客户。"""
    order_no, tracking_no, _ = _seed_order()
    with session_scope() as session:
        order = session.execute(
            select(Order).where(Order.order_no == order_no)
        ).scalar_one()
        owner_id = order.customer_id
        other = Customer(
            customer_no=f"CUST-TOOL-OTHER-{uuid.uuid4().hex[:8]}",
            customer_name="其他客户",
            status=1,
        )
        session.add(other)
        session.flush()
        other_id = other.id

    assert get_order(order_no=order_no, customer_id=owner_id)["found"] is True
    assert get_order(order_no=order_no, customer_id=other_id)["found"] is False
    assert (
        get_tracking_info(tracking_no=tracking_no, customer_id=other_id)["found"]
        is False
    )


def test_get_order_tool() -> None:
    order_no, _, _ = _seed_order()
    result = get_order(order_no=order_no)
    assert result["found"] is True
    assert result["source"] == "database"
    assert result["order_status"] == "pending_payment"
    assert result["items"][0]["product_name"] == "工具商品"
    assert result["items"][0]["subtotal"] == 120.0
    assert result["payments"][0]["payment_method"] == "alipay"
    assert result["shipping_address"] == "北京市朝阳区测试路 1 号"
    assert result["logistics"]["logistics_no"]


def test_modify_and_cancel_order_tools() -> None:
    order_no, _, _ = _seed_order()
    modified = modify_order(
        order_no=order_no,
        shipping_address="上海市浦东新区测试路 2 号",
        remark="工具修改",
    )
    assert modified["modified"] is True
    assert modified["after"]["shipping_address"].startswith("上海市")

    cancelled = cancel_order(order_no=order_no, reason="工具取消")
    assert cancelled["cancelled"] is True
    assert cancelled["current_status"] == "cancelled"

    after = get_order(order_no=order_no)
    assert after["order_status"] == "cancelled"
    assert "工具取消" in (after["remark"] or "")


def test_logistics_tools() -> None:
    _, logistics_no, logistics_id = _seed_order()
    result = get_tracking_info(tracking_no=logistics_no)
    assert result["found"] is True
    assert result["shipping_status"] == "in_transit"
    assert result["events"]

    reported = report_logistics_issue(
        issue_type="damaged",
        tracking_no=logistics_no,
        description="外包装破损",
    )
    assert reported["reported"] is True
    assert reported["shipping_status"] == "delayed"

    after = get_tracking_info(tracking_no=logistics_no)
    assert after["is_abnormal"] is True
    assert after["tracking_info"]["is_abnormal"] is True
    assert after["events"][-1]["issue_type"] == "damaged"
