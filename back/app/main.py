"""FastAPI 应用入口模块，负责创建应用实例、注册全局组件并管理应用生命周期。

实现了四个核心功能：
1. 应用初始化：创建 FastAPI 实例，配置标题、版本、接口文档与描述信息。
2. 组件注册：注册全局异常处理器、HTTP 中间件、API v1 路由与健康检查路由。
3. 生命周期管理：启动时初始化日志、数据库、探测依赖并回收残留沙箱容器；关闭时释放 Redis/Milvus/数据库连接。
4. 命令行启动：直接运行本文件时通过 uvicorn 启动服务。

启动：
    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
接口文档：
    http://127.0.0.1:8000/docs

核心流程：
1. 应用生命周期管理（lifespan）
启动初始化与关闭清理
启动时调用 setup_logging、按配置执行 init_db、探测 PostgreSQL/Redis/Milvus 健康状态并调用 sandbox_manager.cleanup_orphans 回收残留容器；关闭时再次回收容器并依次 close_redis、close_milvus、dispose_engine。

2. 应用实例创建（create_app）
配置 FastAPI 与注册组件
创建带标题、版本、描述和 lifespan 的 FastAPI 实例，注册 register_exception_handlers 与 register_middlewares，挂载 api_router（前缀 settings.api_v1_prefix）和 health_router，并定义根路径服务信息接口 root。

3. 模块级导出（app）
供 ASGI 服务器加载
调用 create_app() 生成模块级 app 实例，供 uvicorn 等服务器引用。

4. 命令行启动（__main__）
本地开发运行
直接运行本文件时调用 setup_logging 并使用 settings 中的 host、port、debug、log_level 通过 uvicorn.run 启动 app.main:app。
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


# 应用生命周期管理：进入 yield 前执行启动逻辑，退出后执行关闭清理逻辑
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 初始化日志系统
    setup_logging()
    logger.info("=" * 64)
    logger.info("%s v%s 启动中（%s）", settings.app_name, settings.app_version, settings.app_env)
    logger.info("API 文档: http://127.0.0.1:%s/docs", settings.port)

    # 如配置开启自动建表，则初始化数据库表结构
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
        # 应用运行期间挂起在这里，等待关闭信号
        yield
    finally:
        # 应用关闭：回收沙箱容器并依次释放各依赖连接
        logger.info("应用关闭，释放连接资源")
        removed = sandbox_manager.cleanup_orphans()
        if removed:
            logger.info("关闭时回收残留沙箱容器 %s 个", removed)
        close_redis()
        close_milvus()
        dispose_engine()


# 创建并配置 FastAPI 应用实例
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

    # 注册全局异常处理器与 HTTP 中间件
    register_exception_handlers(app)
    register_middlewares(app)

    # 挂载 API v1 业务路由（统一前缀 /api/v1）
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    # 根路径健康检查（供容器探针/负载均衡使用）
    app.include_router(health_router.router)

    # 根路径接口：返回服务基本信息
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


# 模块级应用实例，供 uvicorn 等 ASGI 服务器引用
app = create_app()


# 直接运行本文件时通过 uvicorn 启动开发服务器
if __name__ == "__main__":
    setup_logging()
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_level=settings.log_level.lower(),
    )
