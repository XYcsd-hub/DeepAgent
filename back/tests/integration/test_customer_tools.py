"""客户工具集成测试：数据库路径使用 customers + customer_memberships。"""

from __future__ import annotations

import uuid

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Customer, CustomerMembership
from app.tools.customer.get_customer_info import get_customer_info
from app.tools.customer.get_membership import get_membership
from app.tools.customer.update_customer_info import update_customer_info


def _create_customer() -> int:
    suffix = uuid.uuid4().hex[:8]
    with session_scope() as session:
        customer = Customer(
            customer_no=f"CUST-TOOL-{suffix}",
            customer_name="工具测试客户",
            phone="13600001111",
            email=f"tool_{suffix}@example.com",
            company="工具测试公司",
            customer_source="api",
            customer_level="vip",
            status=1,
        )
        session.add(customer)
        session.flush()
        session.add(
            CustomerMembership(
                customer_id=customer.id,
                membership_level="silver",
                points=321,
                growth_value=123,
                status=1,
            )
        )
        return customer.id


def test_get_customer_info_tool() -> None:
    customer_id = _create_customer()
    try:
        result = get_customer_info(customer_id=customer_id)
        assert result["found"] is True
        assert result["source"] == "database"
        assert result["customer_name"] == "工具测试客户"
        assert result["membership"]["membership_level"] == "silver"
        assert result["membership"]["points"] == 321
    finally:
        with session_scope() as session:
            customer = session.get(Customer, customer_id)
            if customer is not None:
                session.delete(customer)


def test_get_membership_tool() -> None:
    customer_id = _create_customer()
    try:
        result = get_membership(customer_id=customer_id)
        assert result["found"] is True
        assert result["membership_level"] == "silver"
        assert result["points"] == 321
        assert result["growth_value"] == 123
    finally:
        with session_scope() as session:
            customer = session.get(Customer, customer_id)
            if customer is not None:
                session.delete(customer)


def test_update_customer_info_tool() -> None:
    customer_id = _create_customer()
    try:
        result = update_customer_info(
            customer_id=customer_id,
            customer_name="更新后的工具客户",
            phone="13600002222",
            remark="工具更新",
        )
        assert result["updated"] is True
        assert result["source"] == "database"
        assert result["after"]["customer_name"] == "更新后的工具客户"
        assert result["after"]["phone"] == "13600002222"
        assert "tags" not in result["after"]

        with session_scope() as session:
            customer = session.get(Customer, customer_id)
            assert customer is not None
            assert customer.customer_name == "更新后的工具客户"
            assert customer.phone == "13600002222"
    finally:
        with session_scope() as session:
            customer = session.get(Customer, customer_id)
            if customer is not None:
                session.delete(customer)
