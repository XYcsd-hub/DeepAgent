"""中间件：请求追踪、耗时统计、访问日志与 CORS。"""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.logging import request_id_var

logger = logging.getLogger("app.access")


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
