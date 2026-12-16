"""
FastAPI 全局异常处理模块：把异常统一转换为标准响应结构，避免泄露内部细节。

核心流程：
1. 注册异常处理器（register_exception_handlers）
挂载到 FastAPI 应用
接收 app 实例，依次通过 app.exception_handler 注册 AppException、RequestValidationError、StarletteHTTPException、IntegrityError、SQLAlchemyError 与 Exception 的处理函数。

2. 请求与状态码辅助（_request_id / _status_to_code）
提取上下文信息
_request_id 从 request.state 读取请求 ID（缺失返回 "-"）；_status_to_code 将 HTTP 状态码乘以 100 得到业务错误码。

3. 业务与参数异常处理（_app_exception_handler / _validation_handler）
返回标准失败响应
业务异常按 status_code 记录警告或错误日志并调用 fail 返回统一结构；参数校验异常将字段位置、消息、类型整理为 details 列表后返回 422。

4. HTTP 与数据库异常处理（_http_exception_handler / _integrity_handler / _database_handler）
转换框架与持久层异常
HTTP 异常复用 detail 生成错误响应；IntegrityError 返回 409 冲突码；SQLAlchemyError 返回 500 数据库错误码，调试模式下额外记录异常详情。

5. 未处理异常兜底（_unhandled_handler）
避免泄露内部错误
捕获未预期 Exception 并记录堆栈，非调试环境仅返回“服务器内部错误”，统一使用 ErrorCode.INTERNAL。
"""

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

# 获取请求ID
def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "-")

# 将 HTTP 状态码转换为业务错误码
def _status_to_code(status_code: int) -> int:
    return status_code * 100

# 注册异常处理程序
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

    # 参数校验异常处理
    @app.exception_handler(RequestValidationError)
    # RequestValidationError 是 FastAPI 框架在请求数据校验失败时内部抛出的异常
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

    # HTTP 异常处理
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

    # 数据库约束冲突处理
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

    # 数据库异常处理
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

    # 未处理异常处理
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
