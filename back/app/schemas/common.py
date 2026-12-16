"""通用请求/响应数据结构。

定义全项目复用的包装结构：统一响应体、分页数据与查询参数、
简单消息/ID 响应，以及健康检查结果模型。

核心流程：
1. 统一响应包装（ApiResponse）
包裹接口返回
泛型模型定义 code（默认 0 表示成功）、message（默认 success）与 data，统一全项目 API 响应格式。

2. 分页结构与查询参数（PageData / PageQuery）
承载分页数据
PageData 包含 items、total、page、page_size 与 pages；PageQuery 约束 page 从 1 起、page_size 默认 10 且范围 1~200。

3. 简单响应模型（MessageResponse / IdResponse）
返回操作结果与主键
MessageResponse 仅返回 message；IdResponse 返回 id，用于简洁的操作结果响应。

4. 健康检查模型（HealthComponent / HealthStatus）
描述系统健康状态
HealthComponent 记录组件名 name、healthy 与 detail；HealthStatus 汇总 status、version、environment、components 列表与 timestamp。

5. 类型别名（JsonDict）
统一 JSON 字典类型
定义 JsonDict = dict[str, Any]，供各模块标注任意 JSON 字典字段。
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


# 统一 API 响应包装
class ApiResponse(BaseModel, Generic[T]):
    # 业务状态码，0 表示成功
    code: int = 0
    message: str = "success"
    data: T | None = None


# 分页数据包装
class PageData(BaseModel, Generic[T]):
    # 当前页数据列表
    items: list[T] = Field(default_factory=list)
    # 记录总数
    total: int = 0
    page: int = 1
    page_size: int = 10
    # 总页数
    pages: int = 0


# 分页查询参数
class PageQuery(BaseModel):
    # 页码从 1 开始
    page: int = Field(1, ge=1)
    # 每页条数，限制 1~200
    page_size: int = Field(10, ge=1, le=200)


# 简单消息响应
class MessageResponse(BaseModel):
    message: str = "success"


# 简单 ID 响应
class IdResponse(BaseModel):
    id: int


# 健康检查子组件
class HealthComponent(BaseModel):
    name: str
    healthy: bool
    # 组件状态详情
    detail: str | None = None


# 系统健康状态
class HealthStatus(BaseModel):
    # 总体状态、版本与运行环境
    status: str
    version: str
    environment: str
    components: list[HealthComponent] = Field(default_factory=list)
    timestamp: str | None = None


# 通用 JSON 字典类型别名
JsonDict = dict[str, Any]
