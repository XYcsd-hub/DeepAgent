"""退款 / 投诉 / 工单工具集成测试（24 表结构）。

核心流程：
1. 准备已支付订单（_seed_paid_order）
构造售后测试数据
在事务中创建客户并通过 OrderService 创建已支付订单，返回客户 ID、订单号与订单 ID。

2. 退款工具链路（test_refund_tools）
验证退款资格、创建与查询
调用 check_refund_eligibility 断言可退且来源为数据库，再 create_refund 创建待审核退款并 query_refund 校验状态与状态文案。

3. 投诉工具链路（test_complaint_tools）
验证投诉分析与方案生成
调用 analyze_complaint 分析物流投诉文本并断言语义类型与严重度，再 generate_solution 断言生成步骤与升级标记。

4. 工单工具链路（test_ticket_tools）
验证工单全流程与日志
依次调用 create_ticket、assign_ticket、update_ticket、close_ticket，断言各阶段状态与优先级，并查询 Ticket/TicketLog 确认至少产生 3 条日志。
"""

from __future__ import annotations

import uuid

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Customer
from app.schemas.order import OrderCreate, OrderItemCreate, PaymentCreate
from app.services.order_service import OrderService
from app.tools.complaint.analyze_complaint import analyze_complaint
from app.tools.complaint.generate_solution import generate_solution
from app.tools.refund.check_refund_eligibility import check_refund_eligibility
from app.tools.refund.create_refund import create_refund
from app.tools.refund.query_refund import query_refund
from app.tools.ticket.assign_ticket import assign_ticket
from app.tools.ticket.close_ticket import close_ticket
from app.tools.ticket.create_ticket import create_ticket
from app.tools.ticket.update_ticket import update_ticket


def _seed_paid_order() -> tuple[int, str, int]:
    suffix = uuid.uuid4().hex[:8]
    with session_scope() as session:
        customer = Customer(
            customer_no=f"CUST-AS-TOOL-{suffix}",
            customer_name="售后工具客户",
            phone="13200001111",
            status=1,
        )
        session.add(customer)
        session.flush()
        customer_id = customer.id
        order = OrderService(session).create_order(
            OrderCreate(
                customer_id=customer_id,
                total_amount=88.0,
                order_status="paid",
                payment_status="paid",
                paid_amount=88.0,
                shipping_address="广东省深圳市南山区 1 号",
                items=[
                    OrderItemCreate(
                        product_name="售后工具商品",
                        quantity=1,
                        unit_price=88.0,
                    )
                ],
                payment=PaymentCreate(
                    payment_method="alipay",
                    amount=88.0,
                    payment_status="paid",
                ),
            )
        )
        return customer_id, order.order_no, order.id


def test_refund_tools() -> None:
    _, order_no, _ = _seed_paid_order()
    eligibility = check_refund_eligibility(order_no=order_no, reason="质量问题")
    assert eligibility["eligible"] is True
    assert eligibility["source"] == "database"

    created = create_refund(order_no=order_no, reason="质量问题", description="破损")
    assert created["created"] is True
    assert created["refund_status"] == "pending"
    assert created["refund_amount"] == 88.0
    assert created["payment_id"]

    queried = query_refund(refund_no=created["refund_no"])
    assert queried["found"] is True
    assert queried["refund_status"] == "pending"
    assert queried["status_text"] == "待审核"


def test_complaint_tools() -> None:
    analyzed = analyze_complaint(
        content="物流三天没有更新，包裹一直滞留，快递不派送，已经多次投诉，非常失望"
    )
    assert analyzed["analyzed"] is True
    assert analyzed["complaint_type"] == "logistics"
    assert analyzed["severity"] in {"high", "urgent"}

    solution = generate_solution(
        category="logistics", severity="high", customer_id=None
    )
    assert solution["generated"] is True
    assert solution["complaint_type"] == "logistics"
    assert solution["steps"]
    assert solution["escalate"] is True


def test_ticket_tools() -> None:
    customer_id, order_no, _ = _seed_paid_order()
    created = create_ticket(
        title="工具工单",
        description="客户需要人工跟进",
        customer_id=customer_id,
        order_no=order_no,
        ticket_type="logistics",
        priority="high",
        source="chat",
    )
    assert created["created"] is True
    assert created["ticket_type"] == "logistics"
    assert created["status"] == "open"
    ticket_no = created["ticket_no"]

    assigned = assign_ticket(ticket_no=ticket_no, assignee_id=1, note="转人工")
    assert assigned["assigned"] is True
    assert assigned["status"] == "assigned"

    updated = update_ticket(
        ticket_no=ticket_no,
        status="in_progress",
        priority="urgent",
        note="已联系客户",
    )
    assert updated["updated"] is True
    assert updated["status"] == "in_progress"
    assert updated["priority"] == "urgent"

    closed = close_ticket(ticket_no=ticket_no, resolution="问题已解决", note="回访完成")
    assert closed["closed"] is True
    assert closed["status"] == "closed"
    assert closed["resolution"] == "问题已解决"

    from app.database.postgres.models import Ticket, TicketLog

    with session_scope() as session:
        ticket = session.query(Ticket).filter(Ticket.ticket_no == ticket_no).one()
        log_count = session.query(TicketLog).filter(TicketLog.ticket_id == ticket.id).count()
        assert log_count >= 3
