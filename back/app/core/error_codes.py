"""统一错误码。

约定：``0`` 表示成功；4xxxx/5xxxx 为 HTTP 状态码 * 100 的细分编码，
便于前端按 code 分支处理。新增错误码时保持稳定，不随意修改已有值。
"""

from __future__ import annotations


class ErrorCode:
    SUCCESS = 0

    BAD_REQUEST = 40000
    VALIDATION = 42200
    UNAUTHORIZED = 40100
    FORBIDDEN = 40300
    NOT_FOUND = 40400
    METHOD_NOT_ALLOWED = 40500
    CONFLICT = 40900
    APPROVAL_REQUIRED = 40901
    RATE_LIMITED = 42900

    INTERNAL = 50000
    DATABASE = 50010
    DEPENDENCY = 50300


__all__ = ["ErrorCode"]
