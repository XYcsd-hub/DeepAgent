"""数据库基础设施集成测试。"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.database.postgres.base import Base
from app.database.postgres.connection import check_schema, session_scope
from app.database.postgres.models import Role


def test_metadata_contains_exactly_24_tables() -> None:
    assert len(Base.metadata.tables) == 24


def test_schema_matches_database() -> None:
    result = check_schema()
    assert result["ok"], result
    assert result["expected_count"] == 24
    assert result["missing_tables"] == []
    assert result["extra_tables"] == []
    assert result["column_mismatches"] == {}


def test_session_scope_commits() -> None:
    code = f"test_role_{uuid.uuid4().hex[:8]}"
    with session_scope() as session:
        session.add(Role(role_code=code, role_name="测试角色", description="commit"))
    with session_scope() as session:
        role = session.execute(
            select(Role).where(Role.role_code == code)
        ).scalar_one_or_none()
        assert role is not None
        session.delete(role)


def test_session_scope_rolls_back() -> None:
    code = f"rollback_{uuid.uuid4().hex[:8]}"
    with pytest.raises(RuntimeError):
        with session_scope() as session:
            session.add(Role(role_code=code, role_name="回滚角色"))
            raise RuntimeError("boom")
    with session_scope() as session:
        assert (
            session.execute(
                select(Role).where(Role.role_code == code)
            ).scalar_one_or_none()
            is None
        )
