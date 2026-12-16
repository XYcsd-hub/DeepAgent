"""Alembic 基线迁移测试：测试库应处于 head 且包含 24 张规范表。

核心流程：
1. 读取迁移配置（Config / ScriptDirectory）
定位 Alembic head
加载 alembic.ini 与 migrations 目录，通过 ScriptDirectory.get_current_head() 获取 head 版本号。

2. 校验数据库版本（test_alembic_head_applied）
确认测试库处于 head
连接数据库查询 alembic_version 表的 version_num，断言其与脚本 head 一致。

3. 校验表数量（test_database_has_24_project_tables）
确认 24 张规范表
通过 inspect 读取 public schema 表名，排除 alembic_version 后断言表数量等于 24。
"""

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
