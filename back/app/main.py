"""FastAPI 应用入口。

启动：
    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
接口文档：
    http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from app.api.v1 import api_router
from app.api.v1 import health as health_router
from app.core.config import settings
from app.core.exception_handler import register_exception_handlers
from app.core.logging import setup_logging
from app.core.middleware import register_middlewares
from app.database.milvus.connection import close_milvus, milvus_health
from app.database.postgres.connection import check_database, dispose_engine, init_db
from app.database.redis.connection import close_redis, redis_health
from app.harness.sandbox.sandbox_manager import sandbox_manager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info("=" * 64)
    logger.info("%s v%s 启动中（%s）", settings.app_name, settings.app_version, settings.app_env)
    logger.info("API 文档: http://127.0.0.1:%s/docs", settings.port)

    if settings.auto_init_db:
        init_db()

    # 依赖健康状态只记录，不阻断启动（脚手架阶段允许无 PG/Redis/Milvus 运行）
    db_ok, db_detail = check_database()
    redis_ok, _ = redis_health()
    milvus_ok, _ = milvus_health()
    logger.info(
        "依赖状态 postgres=%s redis=%s milvus=%s",
        "ok" if db_ok else f"unavailable({db_detail[:60]})",
        "ok" if redis_ok else "unavailable",
        "ok" if milvus_ok else "unavailable",
    )
    # 回收上次进程异常退出后遗留的沙箱容器（按 harness.sandbox 标签）
    removed = sandbox_manager.cleanup_orphans()
    if removed:
        logger.info("启动时回收残留沙箱容器 %s 个", removed)
    logger.info("=" * 64)
    try:
        yield
    finally:
        logger.info("应用关闭，释放连接资源")
        removed = sandbox_manager.cleanup_orphans()
        if removed:
            logger.info("关闭时回收残留沙箱容器 %s 个", removed)
        close_redis()
        close_milvus()
        dispose_engine()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "智能客服与工单处理系统后端 API。\n\n"
            "架构：FastAPI + Deep Agent（Supervisor/Planner/Executor/SubAgent）"
            " + Agent Harness（Runtime/Lifecycle/Tool/Permission/Memory/Skill/Event/State）。"
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    register_exception_handlers(app)
    register_middlewares(app)

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    # 根路径健康检查（供容器探针/负载均衡使用）
    app.include_router(health_router.router)

    @app.get("/", tags=["系统"], summary="服务信息")
    async def root() -> dict:
        return {
            "code": 0,
            "message": "success",
            "data": {
                "name": settings.app_name,
                "version": settings.app_version,
                "environment": settings.app_env,
                "docs": "/docs",
                "api_prefix": settings.api_v1_prefix,
            },
        }

    return app


app = create_app()


if __name__ == "__main__":
    setup_logging()
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_level=settings.log_level.lower(),
    )
