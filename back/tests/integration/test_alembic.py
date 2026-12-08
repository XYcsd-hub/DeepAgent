"""Alembic 基线迁移测试：测试库应处于 head 且包含 24 张规范表。"""

from __future__ import annotations

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.core.config import BACKEND_DIR
from app.database.postgres.connection import get_engine


def test_alembic_head_applied() -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    head = ScriptDirectory.from_config(config).get_current_head()
    with get_engine().connect() as connection:
        version = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar()
    assert version == head


def test_database_has_24_project_tables() -> None:
    tables = set(inspect(get_engine()).get_table_names(schema="public"))
    assert len(tables - {"alembic_version"}) == 24
