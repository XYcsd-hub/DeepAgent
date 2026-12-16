"""
PostgreSQL 数据访问层。

统一导出 ORM 基类、时间戳 Mixin 以及数据库连接、会话、初始化与健康检查能力：
1. Base / TimestampMixin：ORM 声明式基类与公共时间字段。
2. get_engine / get_session_factory：惰性创建引擎与会话工厂。
3. session_scope：脚本与后台任务使用的事务上下文。
4. init_db / check_database / dispose_engine：建表、连通性检查与连接池释放。

核心流程：
1. ORM 基础导出（Base / TimestampMixin）
提供模型声明基础
从 base 模块导出声明式基类与公共时间字段 Mixin，供所有 ORM 模型继承。

2. 连接与事务导出（get_engine / get_session_factory / session_scope）
提供数据库访问入口
从 connection 模块导出引擎、会话工厂与事务上下文，业务层通过会话执行数据库操作。

3. 初始化与运维导出（init_db / check_database / dispose_engine）
数据库生命周期管理
导出建表初始化、连通性检查与连接池释放能力，便于应用启动和健康检查调用。
"""

from app.database.postgres.base import Base, TimestampMixin
from app.database.postgres.connection import (
    check_database,
    dispose_engine,
    get_engine,
    get_session_factory,
    init_db,
    session_scope,
)

__all__ = [
    "Base",
    "TimestampMixin",
    "get_engine",
    "get_session_factory",
    "session_scope",
    "init_db",
    "check_database",
    "dispose_engine",
]
