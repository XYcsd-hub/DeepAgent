"""
全局配置模块。

配置项来源于环境变量与 ``back/.env``。文档确定的技术选型为
PostgreSQL / Redis / Milvus / Ollama & OpenAI 兼容接口。``DATABASE_URL``
可显式覆盖主库连接串；自动化测试使用独立的 ``<主库名>_test`` 测试库。

核心流程：
1. 配置模型定义（Settings）
声明全部配置项
通过 BaseSettings 定义应用、安全、跨域、数据库、Redis、Milvus、LLM、记忆、RAG、Agent、沙箱、邮件等字段与默认值，model_config 指定从 back/.env 读取并忽略大小写与多余项。

2. 环境名称归一化（Settings._normalize_env）
兼容环境别名
field_validator 在解析前将 app_env 的 dev/local、test/pytest、prod 等别名转换为标准的 development/testing/production。

3. 生产环境校验（Settings._validate_environment）
阻止不安全配置
model_validator 在模型构建后检查生产环境是否关闭 debug、替换默认 SECRET_KEY 与管理员密码、CORS 不使用通配符且关闭 ALLOW_DEMO_DATA。

4. 派生连接信息（sqlalchemy_url / test_sqlalchemy_url / effective_redis_url / test_redis_url / effective_milvus_uri / knowledge_path）
计算实际连接地址
通过属性按需拼接 PostgreSQL、独立测试库、Redis、测试 Redis、Milvus 连接串及知识库目录绝对路径，并由 _normalize_database_url 统一 PostgreSQL 驱动前缀。

5. 全局单例获取（get_settings / settings）
缓存并共享配置
get_settings 使用 lru_cache 缓存 Settings 实例，模块级 settings 在导入时创建并供全项目共享。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

# 生产环境禁止使用的默认值（仅用于校验，不会写回配置）
_DEFAULT_SECRET_KEY = "please-change-this-secret-key-in-production"
_DEFAULT_ADMIN_PASSWORD = "admin123"


class Settings(BaseSettings):
    """应用配置（大小写不敏感，自动读取 back/.env）。"""

    #Pydantic Settings 的配置类设置，主要作用是：指定程序从哪里读取 .env 环境变量文件，以及如何处理读取到的配置项
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ------------------------------------------------------------------ 应用
    app_name: str = "智能客服与工单处理系统"
    app_version: str = "0.1.0"
    app_env: Literal["development", "testing", "production"] = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"
    log_dir: str = "logs"
    # 查不到数据时是否允许回退演示数据；生产环境必须关闭
    allow_demo_data: bool = False

    # ------------------------------------------------------------------ 安全
    secret_key: str = "please-change-this-secret-key-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24
    refresh_token_expire_days: int = 7
    admin_username: str = "admin"
    admin_password: str = "admin123"
    admin_email: str = "admin@example.com"

    # ------------------------------------------------------------------ 跨域
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # ------------------------------------------------------------------ 数据库
    database_url: str | None = None
    pg_url: str | None = None
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_db: str = "harness_postgresql"
    db_echo: bool = False
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_pool_recycle: int = 1800
    db_pool_timeout: int = 30
    db_connect_timeout: int = 5
    auto_init_db: bool = False
    auto_seed_db: bool = False

    # 独立测试库：为空时由 sqlalchemy_url 派生（库名追加 _test）
    test_database_url: str | None = None
    test_redis_database: int = 15

    # ------------------------------------------------------------------ Redis
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_password: str = ""
    redis_database: int = 0
    redis_url: str | None = None
    redis_pool_size: int = 20
    redis_connect_timeout: float = 2.0
    redis_socket_timeout: float = 3.0
    redis_health_check_interval: int = 30

    # ------------------------------------------------------------------ Milvus
    milvus_uri: str = "http://localhost:19530"
    milvus_host: str = "localhost"
    milvus_port: int = 19530
    milvus_user: str = "root"
    milvus_password: str = "299227529"
    milvus_database: str = "default"
    milvus_collection: str = "customer_service_knowledge"
    embedding_dim: int = 1024

    # ------------------------------------------------------------------ LLM
    llm_provider: Literal["mock", "openai", "ollama", "auto"] = "mock"
    llm_name: str = "deepseek-chat"
    llm_key: str = ""
    llm_url: str = "https://api.deepseek.com/v1"
    llm_temperature: float = 0.3
    llm_timeout: int = 60
    llm_max_tokens: int = 2048
    llm_mock_delay_ms: int = 20

    ollama_model: str = "qwen2.5:7b"
    ollama_base_url: str = "http://localhost:11434"

    # ------------------------------------------------------------------ 记忆
    window_memory_size: int = 6
    window_memory_expire: int = 3600
    short_term_prefix: str = "cs:memory:short:"
    summary_prefix: str = "cs:memory:summary:"

    # ------------------------------------------------------------------ RAG
    rag_top_k: int = 3
    rag_candidate_k: int = 10
    rag_max_doc_chars: int = 1500
    rag_max_context_chars: int = 6000
    reranker_model_path: str | None = None
    knowledge_dir: str = "data/knowledge"

    # ------------------------------------------------------------------ Agent
    max_concurrent_tasks: int = 5
    task_timeout_seconds: int = 300
    approval_ttl_seconds: int = 3600

    # ------------------------------------------------------------------ 沙箱
    sandbox_enabled: bool = True
    sandbox_image: str = "python:3.12.16-bookworm"
    sandbox_timeout_seconds: int = 10
    sandbox_max_timeout_seconds: int = 30
    sandbox_memory_mb: int = 256
    sandbox_cpus: float = 0.5
    sandbox_pids_limit: int = 64
    sandbox_max_code_bytes: int = 65536
    sandbox_max_output_bytes: int = 65536
    sandbox_max_concurrency: int = 2
    sandbox_network_enabled: bool = False
    # 工作区（P1）
    sandbox_workspace_enabled: bool = True
    sandbox_workspace_image: str = "harness-sandbox:p1"
    sandbox_workspace_dir: str = "data/sandboxes"
    sandbox_workspace_ttl_days: int = 7
    sandbox_workspace_max_bytes: int = 104857600
    sandbox_workspace_max_file_bytes: int = 20971520
    sandbox_workspace_max_files: int = 1000

    # ------------------------------------------------------------------ 邮件
    send_email: str | None = None
    send_email_code: str | None = None
    smtp_server: str = "smtp.qq.com"
    smtp_port: int = 465

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_env(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip().lower()
            if value in {"dev", "local"}:
                return "development"
            if value in {"test", "pytest"}:
                return "testing"
            if value in {"prod"}:
                return "production"
        return value

    @model_validator(mode="after")
    def _validate_environment(self) -> "Settings":
        """生产环境必须关闭调试并替换默认密钥。"""
        if self.app_env == "production":
            if self.debug:
                raise ValueError("生产环境必须设置 DEBUG=false")
            if self.secret_key == _DEFAULT_SECRET_KEY or len(self.secret_key) < 32:
                raise ValueError("生产环境必须配置长度不少于 32 位的 SECRET_KEY")
            if self.admin_password == _DEFAULT_ADMIN_PASSWORD:
                raise ValueError("生产环境必须修改默认管理员密码")
            if "*" in self.cors_origin_list:
                raise ValueError("生产环境不允许 CORS_ORIGINS 使用通配符 *")
            if self.allow_demo_data:
                raise ValueError("生产环境禁止开启 ALLOW_DEMO_DATA")
        return self

    # ------------------------------------------------------------------ 派生属性
    @property
    def is_testing(self) -> bool:
        return self.app_env == "testing"

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        return origins or ["*"]

    @property
    def sqlalchemy_url(self) -> str:
        """最终使用的 SQLAlchemy 连接串（PostgreSQL 为默认选型）。"""
        raw = self.database_url or self.pg_url
        if raw:
            return self._normalize_database_url(raw)
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def test_sqlalchemy_url(self) -> str:
        """独立测试库连接串；默认在原库名后追加 ``_test``。"""
        if self.test_database_url:
            return self._normalize_database_url(self.test_database_url)
        from sqlalchemy.engine import make_url

        url = make_url(self.sqlalchemy_url)
        if not url.database:
            return self.sqlalchemy_url
        name = f"{url.database}_test"
        if not name.replace("_", "").isalnum():
            raise ValueError(f"测试库名不合法: {name}")
        return url.set(database=name).render_as_string(hide_password=False)

    @property
    def effective_redis_url(self) -> str:
        if self.redis_url:
            return self.redis_url
        auth = f":{self.redis_password}@" if self.redis_password else ""
        return f"redis://{auth}{self.redis_host}:{self.redis_port}/{self.redis_database}"

    @property
    def test_redis_url(self) -> str:
        """独立测试 Redis 连接串（默认使用 15 号库）。"""
        from urllib.parse import urlsplit, urlunsplit

        parts = urlsplit(self.effective_redis_url)
        return urlunsplit((parts.scheme, parts.netloc, f"/{self.test_redis_database}", "", ""))

    @property
    def effective_milvus_uri(self) -> str:
        if self.milvus_uri:
            return self.milvus_uri
        return f"http://{self.milvus_host}:{self.milvus_port}"

    @property
    def knowledge_path(self) -> Path:
        path = Path(self.knowledge_dir)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        return path

    @staticmethod
    def _normalize_database_url(url: str) -> str:
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
