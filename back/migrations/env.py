"""Alembic 迁移环境：复用应用配置与 ORM 元数据。

核心流程：
1. 配置与元数据加载（context.config / Base.metadata）
读取迁移配置
加载 alembic.ini 日志配置，将 settings.sqlalchemy_url 写入 sqlalchemy.url，并导入全部 ORM 模型，以 Base.metadata 作为 target_metadata。

2. 迁移模式判断（context.is_offline_mode）
选择执行方式
根据 Alembic 上下文判断处于离线模式还是在线模式，分别调用对应迁移函数。

3. 离线迁移（run_migrations_offline）
生成 SQL 脚本
不建立数据库连接，使用 literal_binds 和 named 参数风格配置上下文，在事务中运行迁移。

4. 在线迁移（run_migrations_online / engine_from_config）
直连数据库执行
使用 NullPool 创建引擎，绑定连接与 target_metadata，在事务中执行 context.run_migrations()。
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import settings
from app.database.postgres.base import Base

# 确保所有模型注册进 metadata
import app.database.postgres.models  # noqa: F401,E402

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", settings.sqlalchemy_url.replace("%", "%%"))
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.sqlalchemy_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
