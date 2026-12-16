"""配置管理单元测试。

核心流程：
1. 清理数据库环境变量（_clear_database_env）
隔离外部配置
autouse 夹具通过 monkeypatch 删除 DATABASE_URL、PG_URL、POSTGRES_* 与 ALLOW_DEMO_DATA 等环境变量。

2. 派生连接串（test_derived_test_urls）
验证默认测试库地址
以 pg_url 构造 Settings，断言 sqlalchemy_url 使用 psycopg 驱动，测试库后缀为 harness_postgresql_test，测试 Redis 为 15 号库。

3. 显式测试库覆盖（test_explicit_test_database_url）
验证自定义测试库配置
传入 test_database_url，断言 test_sqlalchemy_url 指向 custom_test。

4. 生产环境校验（test_production_rejects_debug / test_production_rejects_default_secret / test_production_accepts_hardened_config）
验证生产配置约束
断言生产环境禁止 debug 与默认密钥，合法密钥、管理员密码和 CORS 配置可通过校验并解析为列表。
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings

_PG = "postgresql://postgres:postgres@localhost:5432/harness_postgresql"


@pytest.fixture(autouse=True)
def _clear_database_env(monkeypatch) -> None:
    for key in (
        "DATABASE_URL",
        "PG_URL",
        "TEST_DATABASE_URL",
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_DB",
        "ALLOW_DEMO_DATA",
    ):
        monkeypatch.delenv(key, raising=False)


def test_derived_test_urls() -> None:
    settings = Settings(_env_file=None, pg_url=_PG)
    assert settings.sqlalchemy_url.startswith("postgresql+psycopg://")
    assert settings.test_sqlalchemy_url.endswith("/harness_postgresql_test")
    assert settings.test_redis_url.endswith("/15")


def test_explicit_test_database_url() -> None:
    settings = Settings(
        _env_file=None,
        pg_url=_PG,
        test_database_url="postgresql://u:p@localhost:5432/custom_test",
    )
    assert settings.test_sqlalchemy_url.startswith("postgresql+psycopg://")
    assert settings.test_sqlalchemy_url.endswith("/custom_test")


def test_production_rejects_debug() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", debug=True)


def test_production_rejects_default_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            debug=False,
            secret_key="please-change-this-secret-key-in-production",
            admin_password="changed-password",
        )


def test_production_accepts_hardened_config() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        debug=False,
        secret_key="a" * 40,
        admin_password="changed-password",
        cors_origins="https://example.com",
    )
    assert settings.app_env == "production"
    assert settings.cors_origin_list == ["https://example.com"]
