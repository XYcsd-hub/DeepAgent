"""
SQLAlchemy 声明式基类与公共 Mixin。

``Base.metadata`` 仅注册项目规范中的 24 张 PostgreSQL 表。旧脚手架中
没有对应物理表的模型已全部移除，运行期改用 agent_runs / agent_events /
tool_execution_logs / Redis / Milvus 等规范能力。

实现了两个核心功能：
1. Base：所有 ORM 模型的声明式基类，统一管理表元数据。
2. TimestampMixin：为模型复用 created_at / updated_at 时间字段。

核心流程：
1. 声明式基类（Base）
统一 ORM 元数据入口
继承 DeclarativeBase，所有业务模型通过继承 Base 将表注册到 Base.metadata，供建表与结构核对使用。

2. 公共时间字段（TimestampMixin）
复用创建与更新时间
定义 created_at 与 updated_at 两列，使用数据库 CURRENT_TIMESTAMP 作为默认值并在更新时自动刷新 updated_at。

3. 规范表数量基准（EXPECTED_TABLE_COUNT）
约束表结构范围
记录项目规范要求的 24 张 PostgreSQL 表数量，供 init_db 在建表前校验元数据，避免误建额外表。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 项目规范中的 PostgreSQL 表数量（生产库已存在，不得增删）
EXPECTED_TABLE_COUNT = 24


# ORM 声明式基类
class Base(DeclarativeBase):
    """24 张规范表的 ORM 基类。"""


# 公共时间戳 Mixin
class TimestampMixin:
    """通用创建时间、更新时间字段（与 create_tables.py 保持一致）。"""

    # mapped_column：SQLAlchemy 2.0 声明式列映射写法
    # server_default=text("CURRENT_TIMESTAMP")：由数据库生成默认创建时间
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )
