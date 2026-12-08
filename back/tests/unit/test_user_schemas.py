"""用户管理数据结构单元测试：用户类型与角色列表校验。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.user import SelfProfileUpdate, UserCreate, UserUpdate


def _create_payload(**overrides) -> dict:
    payload = {
        "username": "schema_user",
        "password": "password123",
        "user_type": "staff",
        "role_codes": ["agent"],
    }
    payload.update(overrides)
    return payload


def test_user_create_accepts_valid_staff() -> None:
    user = UserCreate(**_create_payload())
    assert user.user_type == "staff"
    assert user.role_codes == ["agent"]


def test_user_create_accepts_customer_type() -> None:
    user = UserCreate(**_create_payload(user_type="customer", role_codes=["customer"]))
    assert user.user_type == "customer"


@pytest.mark.parametrize("user_type", ["root", "", "STAFF", "admin"])
def test_user_create_rejects_unknown_user_type(user_type: str) -> None:
    with pytest.raises(ValidationError):
        UserCreate(**_create_payload(user_type=user_type))


def test_user_create_requires_role_codes() -> None:
    payload = _create_payload()
    payload.pop("role_codes")
    with pytest.raises(ValidationError):
        UserCreate(**payload)


def test_user_create_rejects_empty_role_codes() -> None:
    with pytest.raises(ValidationError):
        UserCreate(**_create_payload(role_codes=[]))


def test_user_update_accepts_partial_fields() -> None:
    user = UserUpdate(status=0)
    assert user.status == 0
    assert user.role_codes is None


def test_user_update_rejects_unknown_user_type() -> None:
    with pytest.raises(ValidationError):
        UserUpdate(user_type="root")


def test_user_update_rejects_empty_role_codes() -> None:
    with pytest.raises(ValidationError):
        UserUpdate(role_codes=[])


def test_user_update_requires_user_type_when_provided() -> None:
    user = UserUpdate(user_type="customer", role_codes=["customer"])
    assert user.user_type == "customer"


def test_self_profile_update_still_forbids_role_fields() -> None:
    with pytest.raises(ValidationError):
        SelfProfileUpdate(email="a@example.com", role_codes=["admin"])
