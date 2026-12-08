"""PostgreSQL 连接、会话与事务管理。

引擎按需惰性创建；生产库已存在 24 张规范表，``init_db`` 在创建前会先
校验 ORM 元数据表数量，避免误建第 25 张表。
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.database.postgres.base import EXPECTED_TABLE_COUNT, Base

logger = logging.getLogger(__name__)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """获取（惰性创建）全局 SQLAlchemy 引擎。"""
    global _engine
    if _engine is None:
        url = settings.sqlalchemy_url
        kwargs: dict[str, Any] = {
            "echo": settings.db_echo,
            "future": True,
            "pool_pre_ping": True,
        }
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if ":memory:" in url:
                from sqlalchemy.pool import StaticPool

                kwargs["poolclass"] = StaticPool
        else:
            kwargs.update(
                pool_size=settings.db_pool_size,
                max_overflow=settings.db_max_overflow,
                pool_recycle=settings.db_pool_recycle,
                pool_timeout=settings.db_pool_timeout,
                connect_args={"connect_timeout": settings.db_connect_timeout},
            )
        logger.info("创建数据库引擎: %s", _mask(url))
        _engine = create_engine(url, **kwargs)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """获取（惰性创建）会话工厂。"""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    return _session_factory


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """脚本/后台任务事务上下文：正常提交，异常回滚，始终关闭。"""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db(create_all: bool = True) -> bool:
    """初始化数据库结构。返回是否成功（失败不抛出，便于无库启动）。"""
    import app.database.postgres.models  # noqa: F401

    table_count = len(Base.metadata.tables)
    if table_count != EXPECTED_TABLE_COUNT:
        logger.error(
            "ORM 元数据包含 %s 张表，预期 %s 张，拒绝执行 create_all",
            table_count,
            EXPECTED_TABLE_COUNT,
        )
        return False

    try:
        if create_all:
            Base.metadata.create_all(bind=get_engine())
        logger.info("数据库结构初始化完成（%s 张规范表）", table_count)
        return True
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("数据库初始化失败（服务仍可启动）: %s", exc)
        return False


def check_database() -> tuple[bool, str]:
    """连通性检查。对外只返回脱敏后的错误类型。"""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("数据库健康检查失败: %s", type(exc).__name__)
        return False, f"postgres unavailable ({type(exc).__name__})"


def check_schema() -> dict[str, Any]:
    """只读核对 ORM 元数据与真实数据库结构，不做任何写入。

    返回缺失表、额外表、列差异，便于健康检查与验收报告使用。
    """
    import app.database.postgres.models  # noqa: F401

    expected = {name: set(table.columns.keys()) for name, table in Base.metadata.tables.items()}
    result: dict[str, Any] = {
        "expected_count": len(expected),
        "actual_count": 0,
        "missing_tables": [],
        "extra_tables": [],
        "column_mismatches": {},
        "ok": False,
    }
    try:
        inspector = inspect(get_engine())
        all_tables = set(inspector.get_table_names(schema="public"))
    except Exception as exc:  # pragma: no cover - 依赖环境
        result["error"] = str(exc)
        return result

    # alembic_version 是迁移版本元数据表，不计入项目 24 表
    ignored = {"alembic_version"} & all_tables
    actual_tables = all_tables - ignored
    result["ignored_tables"] = sorted(ignored)
    result["actual_count"] = len(actual_tables)
    result["missing_tables"] = sorted(set(expected) - actual_tables)
    result["extra_tables"] = sorted(actual_tables - set(expected))

    mismatches: dict[str, dict[str, list[str]]] = {}
    for table_name, expected_columns in expected.items():
        if table_name not in actual_tables:
            continue
        actual_columns = {
            column["name"]
            for column in inspector.get_columns(table_name, schema="public")
        }
        missing = sorted(expected_columns - actual_columns)
        extra = sorted(actual_columns - expected_columns)
        if missing or extra:
            mismatches[table_name] = {"missing": missing, "extra": extra}
    result["column_mismatches"] = mismatches
    result["ok"] = (
        not result["missing_tables"]
        and not result["extra_tables"]
        and not mismatches
        and result["expected_count"] == result["actual_count"]
    )
    return result


def dispose_engine() -> None:
    """释放连接池。"""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def _mask(url: str) -> str:
    """隐藏连接串中的密码。"""
    if "@" not in url:
        return url
    head, tail = url.split("@", 1)
    if "://" in head and ":" in head.split("://", 1)[1]:
        scheme, creds = head.split("://", 1)
        user = creds.split(":", 1)[0]
        return f"{scheme}://{user}:***@{tail}"
    return url
