"""
全局异常定义。
定义项目中统一的业务异常类型，让不同业务模块在遇到错误时，可以抛出对应的异常，再由 FastAPI 全局异常处理器统一转换成 JSON 响应。

业务异常统一继承 ``AppException``，由 ``exception_handler`` 转成
``{"code": ..., "message": ..., "data": None}`` 响应。

- status_code：HTTP 状态码，用于告诉客户端 HTTP 请求处理结果。
- code：业务错误码，用于告诉前端具体发生了什么业务错误。

核心流程：
1. 异常基类初始化（AppException.__init__）
接收错误信息与覆盖参数
接收 message、code、status_code、data，缺省时回退到类属性默认值，并调用 Exception.__init__ 保存消息。

2. 默认状态与错误码映射（AppException 子类）
按异常类别预设响应
各子类通过类属性绑定 status_code、code 与 message，例如 ValidationError 对应 422/VALIDATION、UnauthorizedError 对应 401/UNAUTHORIZED、NotFoundError 对应 404/NOT_FOUND。

3. 业务与系统异常扩展（BusinessError / ApprovalRequiredError / RateLimitError / ServiceUnavailableError / DatabaseError）
覆盖常见失败场景
分别表达业务处理失败、需要人工审批、限流、依赖不可用与数据库错误，并提供对应错误码。

4. 异常抛出与转换（exception_handler 集成）
交给全局处理器输出
业务模块抛出 AppException 子类后，由 register_exception_handlers 中的 _app_exception_handler 转换为统一 JSON 响应。
"""

from __future__ import annotations

from typing import Any

from app.core.error_codes import ErrorCode


# 业务异常
class AppException(Exception):
    status_code: int = 400
    code: int = ErrorCode.BAD_REQUEST
    message: str = "请求处理失败"

    def __init__(
        self,
        # - |：类型联合运算符，表示可以是其中任意一种类型。
        # - None：也允许为空。
        # - = None：默认值为 None。
        # 意思就是可以为None，默认是None
        message: str | None = None,
        *,
        code: int | None = None,
        status_code: int | None = None,
        data: Any = None,
    ) -> None:
        self.message = message or self.__class__.message
        self.code = code if code is not None else self.__class__.code
        self.status_code = (
            status_code if status_code is not None else self.__class__.status_code
        )
        self.data = data
        super().__init__(self.message)


# 参数校验异常
class ValidationError(AppException):
    status_code = 422
    code = ErrorCode.VALIDATION
    message = "参数校验失败"


# 认证异常
class UnauthorizedError(AppException):
    status_code = 401
    code = ErrorCode.UNAUTHORIZED
    message = "未认证或登录已过期"


# 权限异常
class ForbiddenError(AppException):
    status_code = 403
    code = ErrorCode.FORBIDDEN

    message = "没有权限执行该操作"

# 资源未找到异常
class NotFoundError(AppException):
    status_code = 404
    code = ErrorCode.NOT_FOUND
    message = "资源不存在"

# 资源冲突异常
class ConflictError(AppException):
    status_code = 409
    code = ErrorCode.CONFLICT
    message = "资源冲突"


class BusinessError(AppException):
    status_code = 400
    code = ErrorCode.BAD_REQUEST
    message = "业务处理失败"

# 业务处理异常
class ApprovalRequiredError(AppException):
    status_code = 409
    code = ErrorCode.APPROVAL_REQUIRED
    message = "该操作需要人工审批"

# 限流异常
class RateLimitError(AppException):
    status_code = 429
    code = ErrorCode.RATE_LIMITED
    message = "请求过于频繁，请稍后重试"

# 服务不可用异常
class ServiceUnavailableError(AppException):
    status_code = 503
    code = ErrorCode.DEPENDENCY
    message = "依赖服务不可用"

# 数据库异常
class DatabaseError(AppException):
    status_code = 500
    code = ErrorCode.DATABASE
    message = "数据库操作失败"
