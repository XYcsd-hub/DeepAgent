"""通用请求/响应数据结构。"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    code: int = 0
    message: str = "success"
    data: T | None = None


class PageData(BaseModel, Generic[T]):
    items: list[T] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 10
    pages: int = 0


class PageQuery(BaseModel):
    page: int = Field(1, ge=1)
    page_size: int = Field(10, ge=1, le=200)


class MessageResponse(BaseModel):
    message: str = "success"


class IdResponse(BaseModel):
    id: int


class HealthComponent(BaseModel):
    name: str
    healthy: bool
    detail: str | None = None


class HealthStatus(BaseModel):
    status: str
    version: str
    environment: str
    components: list[HealthComponent] = Field(default_factory=list)
    timestamp: str | None = None


JsonDict = dict[str, Any]
