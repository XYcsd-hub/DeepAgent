"""数据库基础设施集成测试。

核心流程：
1. 元数据表数量（test_metadata_contains_exactly_24_tables）
验证模型定义表数
直接断言 Base.metadata.tables 长度为 24。

2. 数据库结构比对（test_schema_matches_database）
验证库表与模型一致
调用 check_schema 断言 ok、期望表数 24、无缺失/多余表与列差异。

3. 事务提交（test_session_scope_commits）
验证 session_scope 自动提交
写入随机角色并退出上下文，再次查询断言记录存在后删除。

4. 事务回滚（test_session_scope_rolls_back）
验证异常时自动回滚
在 session_scope 内写入角色后抛出 RuntimeError，断言异常传播且库中查不到该角色。
"""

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
