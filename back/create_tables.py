"""创建/核对项目规范的 24 张 PostgreSQL 表。

说明：
    1. 模型定义统一位于 ``app/database/postgres/models``，本脚本不再重复定义。
    2. ``create_all()`` 只创建不存在的表，不删除、不修改已有表结构。
    3. 执行前会校验 ORM 元数据恰好为 24 张表，避免误建非规范表。

用法：
    python create_tables.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

import app.database.postgres.models  # noqa: F401,E402
from sqlalchemy import inspect, text  # noqa: E402

from app.database.postgres.base import EXPECTED_TABLE_COUNT, Base  # noqa: E402
from app.database.postgres.connection import dispose_engine, get_engine  # noqa: E402


def create_all_tables() -> None:
    """创建缺失的规范表，并核对数据库中的实际表清单。"""
    engine = get_engine()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

        model_table_names = sorted(Base.metadata.tables.keys())
        model_table_count = len(model_table_names)
        if model_table_count != EXPECTED_TABLE_COUNT:
            raise RuntimeError(
                f"当前 ORM 模型定义了 {model_table_count} 张表，"
                f"预期为 {EXPECTED_TABLE_COUNT} 张，请检查模型定义。"
            )

        # 只创建不存在的表；不会删除或自动修改已有表
        Base.metadata.create_all(bind=engine)

        inspector = inspect(engine)
        database_table_names = set(inspector.get_table_names(schema="public"))
        missing_tables = [
            name for name in model_table_names if name not in database_table_names
        ]

        print("\nPostgreSQL 数据库连接成功。")
        print(f"目标数据库：{engine.url.database}")
        print(f"ORM 模型定义数量：{model_table_count}")
        print("\n本项目数据表清单：")
        for index, table_name in enumerate(model_table_names, start=1):
            status = "已存在" if table_name in database_table_names else "缺失"
            print(f"{index:02d}. {table_name} [{status}]")

        if missing_tables:
            print("\n以下数据表尚未在 public schema 中找到：")
            for name in missing_tables:
                print(f"- {name}")
            sys.exit(1)
        print("\n检查完成：24 张项目数据表均已存在于 public schema。")
    except Exception as exc:
        print("\nPostgreSQL 数据库初始化失败。")
        print(f"错误信息：{exc}")
        print("\n请检查：")
        print("1. PostgreSQL 服务是否已经启动。")
        print("2. .env 中的 PG_URL 是否正确。")
        print("3. 是否已经安装 SQLAlchemy、psycopg 和 python-dotenv。")
        sys.exit(1)
    finally:
        dispose_engine()


if __name__ == "__main__":
    create_all_tables()
