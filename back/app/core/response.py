"""
统一 API 响应结构模块，
主要作用是：统一 FastAPI 接口返回的数据格式，让前端能够按照固定结构处理成功、失败和分页数据。

核心流程：
1. 响应模型定义（ApiResponse / PageData）
统一数据结构
ApiResponse 定义 code、message、data 三个字段；PageData 定义 items、total、page、page_size、pages 并默认空列表与计数。

2. 成功与失败响应构造（ok / fail）
生成字典响应
ok 默认返回 code=0、message="success" 的字典；fail 默认返回 BAD_REQUEST 错误码的失败字典，两者均包含 data 字段。

3. 分页结果构造（page_result）
计算分页元信息
根据 items、total、page、page_size 用向上取整计算总页数 pages，返回 PageData 实例。
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

from app.core.error_codes import ErrorCode

T = TypeVar("T")


# 统一 API 响应结构
class ApiResponse(BaseModel, Generic[T]):
    code: int = ErrorCode.SUCCESS
    message: str = "success"
    data: T | None = None


# 分页数据结构
class PageData(BaseModel, Generic[T]):
    items: list[T] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 10
    pages: int = 0


# 成功响应
def ok(
    data: Any = None,
    message: str = "success",
    code: int = ErrorCode.SUCCESS,
) -> dict[str, Any]:
    return {"code": code, "message": message, "data": data}

# 失败响应
def fail(
    message: str = "error",
    code: int = ErrorCode.BAD_REQUEST,
    data: Any = None,
) -> dict[str, Any]:
    return {"code": code, "message": message, "data": data}


# 分页结果
def page_result(
    items: list[Any],
    total: int,
    page: int = 1,
    page_size: int = 10,
) -> PageData[Any]:
    pages = (total + page_size - 1) // page_size if page_size else 0
    return PageData(
        items=items, total=total, page=page, page_size=page_size, pages=pages
    )
