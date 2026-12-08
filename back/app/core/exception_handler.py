"""全局异常处理器：把异常统一转换为标准响应结构，避免泄露内部细节。"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppException
from app.core.response import fail

logger = logging.getLogger(__name__)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "-")


def _status_to_code(status_code: int) -> int:
    return status_code * 100


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppException)
    async def _app_exception_handler(request: Request, exc: AppException):
        level = logging.WARNING if exc.status_code < 500 else logging.ERROR
        logger.log(
            level,
            "业务异常 %s %s -> %s(%s): %s [%s]",
            request.method,
            request.url.path,
            exc.__class__.__name__,
            exc.status_code,
            exc.message,
            _request_id(request),
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=jsonable_encoder(
                fail(exc.message, code=exc.code, data=exc.data)
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError):
        details = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()))
            details.append(
                {
                    "field": location,
                    "message": error.get("msg", ""),
                    "type": error.get("type", ""),
                }
            )
        logger.warning(
            "参数校验失败 %s %s [%s]",
            request.method,
            request.url.path,
            _request_id(request),
        )
        return JSONResponse(
            status_code=422,
            content=fail("参数校验失败", code=ErrorCode.VALIDATION, data=details),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception_handler(request: Request, exc: StarletteHTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        return JSONResponse(
            status_code=exc.status_code,
            content=fail(
                message,
                code=_status_to_code(exc.status_code),
                data=None if isinstance(exc.detail, str) else exc.detail,
            ),
        )

    @app.exception_handler(IntegrityError)
    async def _integrity_handler(request: Request, exc: IntegrityError):
        logger.warning(
            "数据库约束冲突 %s %s [%s]: %s",
            request.method,
            request.url.path,
            _request_id(request),
            type(exc).__name__,
        )
        if settings.debug:
            logger.debug("IntegrityError detail: %s", exc)
        return JSONResponse(
            status_code=409,
            content=fail("数据冲突或违反数据库约束", code=ErrorCode.CONFLICT),
        )

    @app.exception_handler(SQLAlchemyError)
    async def _database_handler(request: Request, exc: SQLAlchemyError):
        logger.error(
            "数据库异常 %s %s [%s]: %s",
            request.method,
            request.url.path,
            _request_id(request),
            type(exc).__name__,
        )
        if settings.debug:
            logger.debug("SQLAlchemyError detail: %s", exc)
        return JSONResponse(
            status_code=500,
            content=fail("数据库操作失败", code=ErrorCode.DATABASE),
        )

    @app.exception_handler(Exception)
    async def _unhandled_handler(request: Request, exc: Exception):
        logger.exception(
            "未处理异常 %s %s [%s]",
            request.method,
            request.url.path,
            _request_id(request),
        )
        message: Any = (
            "服务器内部错误"
            if not settings.debug
            else f"{type(exc).__name__}: {exc}"
        )
        return JSONResponse(
            status_code=500,
            content=fail(message, code=ErrorCode.INTERNAL),
        )
