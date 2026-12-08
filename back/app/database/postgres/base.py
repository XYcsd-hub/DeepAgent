"""SQLAlchemy 声明式基类与公共 Mixin。

``Base.metadata`` 仅注册项目规范中的 24 张 PostgreSQL 表。旧脚手架中
没有对应物理表的模型已全部移除，运行期改用 agent_runs / agent_events /
tool_execution_logs / Redis / Milvus 等规范能力。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 项目规范中的 PostgreSQL 表数量（生产库已存在，不得增删）
EXPECTED_TABLE_COUNT = 24


class Base(DeclarativeBase):
    """24 张规范表的 ORM 基类。"""


class TimestampMixin:
    """通用创建时间、更新时间字段（与 create_tables.py 保持一致）。"""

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
