"""pytest 全局夹具。

测试使用**独立 PostgreSQL 测试库**与**独立 Redis 测试库（DB 15）**：
- 测试库默认由 PG_URL 的库名追加 ``_test`` 得到，可用 TEST_DATABASE_URL 覆盖；
- 每次测试会话先重置测试库 public schema，再执行 Alembic upgrade head；
- 测试库名必须以 ``_test`` 结尾，Redis 测试库不得为 0，避免误触生产环境。

核心流程：
1. 测试环境隔离（模块导入）
覆盖环境变量
读取 .env 并计算 _test 后缀的测试库连接串，在导入 app 前写入 DATABASE_URL、APP_ENV=testing、LLM_PROVIDER=mock、Redis DB 15 及测试知识库/沙箱目录等环境变量。

2. 会话级环境准备（prepare_environment / _create_database_if_missing / _reset_public_schema）
重建测试库结构
校验 Redis 为 15 号库，清理并重建知识库与沙箱目录，不存在则创建测试库，删除并重建 public schema 以防误触生产库。

3. 迁移与种子数据（_run_migrations / seed_rbac）
初始化库表与 RBAC
调用 Alembic upgrade head 执行迁移，再调用 scripts.init_db.seed_rbac 写入角色、权限与管理员；随后清空 Redis 15 号库。

4. 会话夹具（client / admin_token / auth_headers / seeded_*）
提供复用测试数据
创建 FastAPI TestClient，登录管理员生成认证头，并按需创建客户、订单、会话、物流等会话级共享数据。

5. 函数夹具与清理（db_session / prepare_environment teardown）
回滚与释放资源
db_session 在用例后回滚并关闭会话；会话结束时关闭 Redis 连接并释放 PostgreSQL 引擎。
"""

from __future__ import annotations

import os
import shutil
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")

_pg_url = os.getenv("TEST_DATABASE_URL") or os.getenv("PG_URL")
if not _pg_url:
    raise RuntimeError("测试需要 TEST_DATABASE_URL 或 PG_URL")

_url = make_url(_pg_url)
TEST_DB_NAME = _url.database
if not TEST_DB_NAME or not TEST_DB_NAME.endswith("_test"):
    TEST_DB_NAME = f"{TEST_DB_NAME}_test"
TEST_DATABASE_URL = _url.set(database=TEST_DB_NAME).render_as_string(
    hide_password=False
)
TEST_KNOWLEDGE_DIR = BACKEND_DIR / "data" / "test_knowledge"
TEST_SANDBOX_DIR = BACKEND_DIR / "data" / "test_sandboxes"

# 必须在导入 app 之前设置环境变量
os.environ.update(
    {
        "DATABASE_URL": TEST_DATABASE_URL,
        "APP_ENV": "testing",
        "DEBUG": "false",
        "SECRET_KEY": "test-secret-key-for-pytest-only-32bytes!",
        "LLM_PROVIDER": "mock",
        "AUTO_INIT_DB": "false",
        "AUTO_SEED_DB": "false",
        "ALLOW_DEMO_DATA": "true",
        "LOG_LEVEL": "WARNING",
        "REDIS_DATABASE": "15",
        "TEST_REDIS_DATABASE": "15",
        "KNOWLEDGE_DIR": str(TEST_KNOWLEDGE_DIR),
        "SANDBOX_WORKSPACE_DIR": str(TEST_SANDBOX_DIR),
    }
)

from fastapi.testclient import TestClient  # noqa: E402


def _create_database_if_missing() -> None:
    admin_engine = create_engine(
        _url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    try:
        with admin_engine.connect() as connection:
            exists = connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": TEST_DB_NAME},
            ).scalar()
            if not exists:
                connection.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    finally:
        admin_engine.dispose()


def _reset_public_schema() -> None:
    if not TEST_DB_NAME.endswith("_test"):
        raise RuntimeError(f"拒绝重置非测试数据库: {TEST_DB_NAME}")
    engine = create_engine(TEST_DATABASE_URL, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            connection.execute(text("CREATE SCHEMA public"))
    finally:
        engine.dispose()


def _run_migrations() -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(config, "head")


@pytest.fixture(scope="session", autouse=True)
def prepare_environment():
    from app.core.config import settings

    if settings.redis_database != 15:
        raise RuntimeError("测试 Redis 必须使用 15 号库")

    shutil.rmtree(TEST_KNOWLEDGE_DIR, ignore_errors=True)
    TEST_KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(TEST_SANDBOX_DIR, ignore_errors=True)
    TEST_SANDBOX_DIR.mkdir(parents=True, exist_ok=True)

    _create_database_if_missing()
    _reset_public_schema()
    _run_migrations()

    from scripts.init_db import seed_rbac

    seed_rbac()

    from app.database.redis.connection import close_redis, get_redis

    close_redis()
    client = get_redis()
    if client is not None:
        client.flushdb()

    yield

    from app.database.postgres.connection import dispose_engine
    from app.database.redis.connection import close_redis as _close_redis

    _close_redis()
    dispose_engine()


@pytest.fixture(scope="session")
def client() -> TestClient:
    from app.main import app

    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(scope="session")
def admin_token(client: TestClient) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "admin123"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["code"] == 0, payload
    return payload["data"]["access_token"]


@pytest.fixture(scope="session")
def auth_headers(admin_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture()
def db_session():
    """函数级数据库会话：测试结束回滚未提交变更并关闭。"""
    from app.database.postgres.connection import get_session_factory

    session = get_session_factory()()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


# ---------------------------------------------------------------------------
# 业务测试共享夹具
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def seeded_customer(client: TestClient, auth_headers: dict) -> dict:
    """创建一个可复用的客户档案。"""
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/api/v1/customers",
        headers=auth_headers,
        json={
            "customer_no": f"CUST-PYTEST-{suffix}",
            "customer_name": f"测试客户{suffix}",
            "phone": "13800009999",
            "status": 1,
            "membership_level": "gold",
            "points": 100,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


@pytest.fixture(scope="session")
def customer_headers(
    client: TestClient, auth_headers: dict, seeded_customer: dict
) -> dict[str, str]:
    """管理员创建 customer 角色账号并绑定到 seeded_customer。"""
    suffix = uuid.uuid4().hex[:8]
    username = f"pytestcust{suffix}"
    created = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": "Passw0rd!",
            "user_type": "customer",
            "role_codes": ["customer"],
        },
    )
    assert created.status_code == 201, created.text
    bind = client.put(
        f"/api/v1/customers/{seeded_customer['id']}",
        headers=auth_headers,
        json={"account_user_id": created.json()["data"]["id"]},
    )
    assert bind.status_code == 200, bind.text
    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "Passw0rd!"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['data']['access_token']}"}


@pytest.fixture()
def customer_for_user(db_session):
    """按账号 ID 查询注册时自动创建的客户档案（测试辅助）。"""
    from sqlalchemy import select

    from app.database.postgres.models import Customer

    def _lookup(user_id: int) -> dict:
        customer = db_session.execute(
            select(Customer).where(Customer.account_user_id == user_id)
        ).scalar_one_or_none()
        assert customer is not None, f"用户 {user_id} 未绑定客户档案"
        return {
            "id": customer.id,
            "customer_no": customer.customer_no,
            "account_user_id": customer.account_user_id,
            "customer_name": customer.customer_name,
        }

    return _lookup


@pytest.fixture(scope="session")
def seeded_order(client: TestClient, auth_headers: dict, seeded_customer: dict) -> dict:
    """创建一个已支付订单，供物流/退款/售后场景复用。"""
    response = client.post(
        "/api/v1/orders",
        headers=auth_headers,
        json={
            "customer_id": seeded_customer["id"],
            "total_amount": 199.0,
            "order_status": "paid",
            "payment_status": "paid",
            "shipping_address": "浙江省杭州市西湖区文三路 100 号",
            "items": [
                {"product_name": "测试商品", "quantity": 1, "unit_price": 199.0}
            ],
            "payment": {"payment_method": "wechat", "amount": 199.0, "payment_status": "paid"},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


@pytest.fixture(scope="session")
def seeded_shipped_order(client: TestClient, auth_headers: dict, seeded_order: dict) -> dict:
    """把 seeded_order 推进到 shipped。必须早于 seeded_delivered_order_8_days 使用。"""
    from app.database.postgres.connection import session_scope
    from app.database.postgres.models import Order

    with session_scope() as session:
        order = session.get(Order, seeded_order["id"])
        order.order_status = "shipped"
    seeded_order["order_status"] = "shipped"
    return seeded_order


@pytest.fixture(scope="session")
def seeded_delivered_order_8_days(
    client: TestClient, auth_headers: dict, seeded_order: dict
) -> dict:
    """把 seeded_order 推进到 delivered，并把 updated_at 回拨 8 天。"""
    from app.database.postgres.connection import session_scope
    from app.database.postgres.models import Order

    eight_days_ago = datetime.now(timezone.utc) - timedelta(days=8)
    with session_scope() as session:
        order = session.get(Order, seeded_order["id"])
        order.order_status = "delivered"
        order.updated_at = eight_days_ago
    seeded_order["order_status"] = "delivered"
    return seeded_order


@pytest.fixture(scope="session")
def seeded_customer_with_conversation(
    client: TestClient, auth_headers: dict, seeded_customer: dict
) -> dict:
    """为客户创建一条带用户消息的会话。"""
    from app.database.postgres.connection import session_scope
    from app.database.postgres.models import Conversation, Message, User

    suffix = uuid.uuid4().hex[:8]
    with session_scope() as session:
        admin = session.query(User).filter(User.username == "admin").one()
        conversation = Conversation(
            session_id=f"pytest-conv-{suffix}",
            user_id=admin.id,
            customer_id=seeded_customer["id"],
            title="测试会话",
            status="active",
            channel="web",
        )
        session.add(conversation)
        session.flush()
        session.add(
            Message(
                conversation_id=conversation.id,
                message_no=1,
                sender_type="user",
                role="user",
                content="我的订单什么时候到？",
            )
        )
    return seeded_customer


@pytest.fixture(scope="session")
def seeded_logistics_stale(
    client: TestClient, auth_headers: dict, seeded_order: dict
) -> dict:
    """创建一条 72 小时未更新的物流单（异常场景）。"""
    from app.database.postgres.connection import session_scope
    from app.schemas.logistics import LogisticsCreate
    from app.services.logistics_service import LogisticsService

    with session_scope() as session:
        logistics = LogisticsService(session).create_logistics(
            LogisticsCreate(
                order_id=seeded_order["id"],
                carrier="顺丰速运",
                shipping_status="in_transit",
                tracking_info={
                    "events": [
                        {
                            "time": (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat(),
                            "location": "杭州市",
                            "description": "到达杭州中转场",
                        }
                    ]
                },
            )
        )
        return {"id": logistics.id, "logistics_no": logistics.logistics_no}


@pytest.fixture(scope="session")
def seeded_logistics_normal(
    client: TestClient, auth_headers: dict, seeded_customer: dict
) -> dict:
    """创建一条正常更新的物流单。

    logistics.order_id 有唯一约束，因此使用独立订单，避免与 stale 夹具冲突。
    """
    from app.database.postgres.connection import session_scope
    from app.schemas.logistics import LogisticsCreate
    from app.services.logistics_service import LogisticsService

    order = client.post(
        "/api/v1/orders",
        headers=auth_headers,
        json={
            "customer_id": seeded_customer["id"],
            "total_amount": 99.0,
            "order_status": "shipped",
            "payment_status": "paid",
            "shipping_address": "浙江省杭州市西湖区文三路 100 号",
            "items": [
                {"product_name": "物流测试商品", "quantity": 1, "unit_price": 99.0}
            ],
        },
    )
    assert order.status_code == 201, order.text

    with session_scope() as session:
        logistics = LogisticsService(session).create_logistics(
            LogisticsCreate(
                order_id=order.json()["data"]["id"],
                carrier="顺丰速运",
                shipping_status="in_transit",
                tracking_info={
                    "events": [
                        {
                            "time": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
                            "location": "杭州市",
                            "description": "运输中",
                        }
                    ]
                },
            )
        )
        return {"id": logistics.id, "logistics_no": logistics.logistics_no}
