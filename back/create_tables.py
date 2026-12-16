"""创建/核对项目规范的 24 张 PostgreSQL 表。

说明：
    1. 模型定义统一位于 ``app/database/postgres/models``，本脚本不再重复定义。
    2. ``create_all()`` 只创建不存在的表，不删除、不修改已有表结构。
    3. 执行前会校验 ORM 元数据恰好为 24 张表，避免误建非规范表。

用法：
    python create_tables.py

核心流程：
1. 环境准备（模块导入）
初始化路径与输出编码
将后端根目录加入 sys.path，并配置标准输出/错误为 UTF-8，随后导入全部 ORM 模型与数据库引擎。

2. 连接与模型校验（get_engine / Base.metadata）
确认数据库与表定义
执行 SELECT 1 验证连接，并检查 Base.metadata 中的表数量是否等于 EXPECTED_TABLE_COUNT（24）。

3. 建表（Base.metadata.create_all）
创建缺失表
调用 create_all 仅创建不存在的表，不删除或修改已有表结构。

4. 表清单核对（inspect / get_table_names）
输出检查结果
查询 public schema 实际表名，逐表打印已存在/缺失状态，存在缺失表时退出码为 1。

5. 资源清理（dispose_engine）
释放连接
无论成功或异常，在 finally 中释放数据库引擎连接池。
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
