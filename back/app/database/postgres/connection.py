"""
PostgreSQL 连接、会话与事务管理。

引擎按需惰性创建；生产库已存在 24 张规范表，``init_db`` 在创建前会先
校验 ORM 元数据表数量，避免误建第 25 张表。

实现了六个核心功能：
1. 连接引擎：get_engine 惰性创建全局 SQLAlchemy 引擎并配置连接池。
2. 会话工厂：get_session_factory 创建 Session 工厂。
3. 事务上下文：session_scope 自动提交、回滚并关闭会话。
4. 结构初始化：init_db 校验 24 张规范表后执行 create_all。
5. 健康检查：check_database / check_schema 检查连通性与表结构一致性。
6. 资源释放：dispose_engine 释放连接池并重置全局状态。

核心流程：
1. 引擎与会话工厂（get_engine / get_session_factory）
惰性创建数据库连接资源
首次调用时根据 settings.sqlalchemy_url 构造全局 Engine（按 SQLite 或 PostgreSQL 配置连接池参数），并创建 sessionmaker 会话工厂。

2. 事务上下文（session_scope）
统一管理会话生命周期
为脚本与后台任务提供上下文管理器，正常退出时提交、异常时回滚，并始终关闭会话。

3. 初始化与结构核对（init_db / check_database / check_schema）
数据库启动与健康检查
init_db 先校验 ORM 元数据为 24 张表再执行 create_all；check_database 执行 SELECT 1 检查连通性；check_schema 只读比对真实表与 ORM 表的缺失表、额外表及列差异。

4. 资源释放与脱敏（dispose_engine / _mask）
连接池清理与日志脱敏
dispose_engine 释放连接池并重置全局引擎与会话工厂；_mask 隐藏连接串中的密码后再写入日志。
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

# 全局引擎与会话工厂（首次使用时惰性创建）
_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


# 获取数据库引擎
def get_engine() -> Engine:
    """获取（惰性创建）全局 SQLAlchemy 引擎。"""
    global _engine
    if _engine is None:
        url = settings.sqlalchemy_url
        kwargs: dict[str, Any] = {
            "echo": settings.db_echo,
            "future": True,
            # 每次取连接前检查可用性，避免使用失效连接
            "pool_pre_ping": True,
        }
        # SQLite 场景（测试）需要特殊连接参数
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if ":memory:" in url:
                from sqlalchemy.pool import StaticPool

                kwargs["poolclass"] = StaticPool
        else:
            # PostgreSQL 连接池配置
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


# 获取会话工厂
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


# 事务上下文管理器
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


# 初始化数据库结构
def init_db(create_all: bool = True) -> bool:
    """初始化数据库结构。返回是否成功（失败不抛出，便于无库启动）。"""
    import app.database.postgres.models  # noqa: F401

    table_count = len(Base.metadata.tables)
    # 先校验表数量，避免模型变更导致误建多余表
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


# 数据库连通性检查
def check_database() -> tuple[bool, str]:
    """连通性检查。对外只返回脱敏后的错误类型。"""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("数据库健康检查失败: %s", type(exc).__name__)
        return False, f"postgres unavailable ({type(exc).__name__})"


# 核对 ORM 元数据与真实表结构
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

    # 逐表比对列集合，记录缺失列与多余列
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


# 释放数据库连接池
def dispose_engine() -> None:
    """释放连接池。"""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


# 脱敏连接串中的密码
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
