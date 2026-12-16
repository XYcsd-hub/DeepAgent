"""
HTTP 中间件配置模块，主要负责在请求进入 FastAPI 和响应返回前，统一执行一些公共操作。
实现了四个核心功能：
1. 请求追踪：为每个 HTTP 请求生成唯一的 Request ID。
2. 耗时统计：记录每个请求的处理时间。
3. 访问日志：记录请求方法、接口路径、响应状态码和耗时。
4. 跨域处理（CORS）：控制哪些前端地址可以访问后端接口。

核心流程：
1. 中间件注册（register_middlewares）
配置 CORS 与请求追踪
读取 settings.cors_origin_list 注册 CORSMiddleware（含凭证控制、允许方法与请求头，暴露 X-Request-ID 与 X-Process-Time），并添加 HTTP 请求追踪中间件 add_request_trace。

2. 请求 ID 生成与绑定（add_request_trace）
建立请求上下文
沿用请求头 X-Request-ID 或生成 uuid4 十六进制值，写入 request.state.request_id 与 request_id_var 上下文变量。

3. 耗时统计与响应头写入（add_request_trace）
返回链路追踪信息
用 time.perf_counter 记录开始时间，在响应头写入 X-Request-ID 和 X-Process-Time（毫秒）。

4. 访问日志与清理（add_request_trace）
记录访问日志并复位上下文
非健康检查路径记录方法、路径、状态码与耗时，异常时记录 500 堆栈并重新抛出，finally 中通过 request_id_var.reset 恢复上下文。
"""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.logging import request_id_var

logger = logging.getLogger("app.access")


# 注册中间件
def register_middlewares(app: FastAPI) -> None:
    origins = settings.cors_origin_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials="*" not in origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Process-Time"],
    )

    # 添加请求追踪
    @app.middleware("http")
    async def add_request_trace(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception:
                elapsed_ms = (time.perf_counter() - started) * 1000
                logger.exception(
                    "%s %s -> 500 (%.1fms) [%s]",
                    request.method,
                    request.url.path,
                    elapsed_ms,
                    request_id,
                )
                raise
            elapsed_ms = (time.perf_counter() - started) * 1000
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Process-Time"] = f"{elapsed_ms:.1f}"
            if not request.url.path.endswith(
                ("/health", "/health/live", "/health/ready")
            ):
                logger.info(
                    "%s %s -> %s (%.1fms) [%s]",
                    request.method,
                    request.url.path,
                    response.status_code,
                    elapsed_ms,
                    request_id,
                )
            return response
        finally:
            request_id_var.reset(token)
