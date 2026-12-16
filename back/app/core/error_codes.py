"""
全局统一错误码模块。

约定：``0`` 表示成功；4xxxx/5xxxx 为 HTTP 状态码 * 100 的细分编码，
便于前端按 code 分支处理。新增错误码时保持稳定，不随意修改已有值。

核心流程：
1. 错误码约定定义（模块说明）
划分编码区间
约定 0 表示成功，4xxxx/5xxxx 为 HTTP 状态码乘 100 的细分编码，便于前端按 code 分支处理。

2. 通用与业务错误码声明（ErrorCode）
集中定义客户端错误码
声明 SUCCESS、BAD_REQUEST、VALIDATION、UNAUTHORIZED、FORBIDDEN、NOT_FOUND、METHOD_NOT_ALLOWED、CONFLICT、APPROVAL_REQUIRED、RATE_LIMITED 等错误码。

3. 服务端错误码声明（ErrorCode）
与服务异常映射
声明 INTERNAL、DATABASE、DEPENDENCY 等服务端错误码，供 exceptions 与 exception_handler 抛出和返回统一业务码。

4. 导出控制（__all__）
限定公开符号
通过 __all__ 仅导出 ErrorCode，避免外部引用来路不明的符号。
"""

from __future__ import annotations


class ErrorCode:
    """全局统一错误码类。
    0	SUCCESS	成功	请求正常完成
40000	BAD_REQUEST	错误请求	请求参数不符合要求
42200	VALIDATION	参数校验失败	缺少必填字段
40100	UNAUTHORIZED	未授权	用户没有登录
40300	FORBIDDEN	禁止访问	用户没有操作权限
40400	NOT_FOUND	资源不存在	查询不到任务
40500	METHOD_NOT_ALLOWED	请求方法不允许	使用错误的 HTTP 方法
40900	CONFLICT	资源冲突	重复创建资源
40901	APPROVAL_REQUIRED	需要审批	Agent 操作需要人工批准
42900	RATE_LIMITED	请求过于频繁	超出接口调用频率限制
50000	INTERNAL	内部服务器错误	未预期的程序异常
50010	DATABASE	数据库错误	数据库操作失败
50300	DEPENDENCY	依赖服务不可用	外部 API 或服务不可用
    """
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
