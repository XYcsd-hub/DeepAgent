"""记忆（Memory）相关的请求/响应数据结构。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MemoryOut(BaseModel):
    """数据库记忆记录结构。"""

    model_config = ConfigDict(from_attributes=True)

    id: str | int
    scope: str = "long_term"
    owner_type: str = "customer"
    owner_id: str
    memory_key: str | None = None
    content: str = ""
    summary: str | None = None
    embedding_id: str | None = None
    importance: float = 0.5
    created_at: datetime | None = None
    updated_at: datetime | None = None


class RememberRequest(BaseModel):
    """写入长期记忆请求。"""

    owner_type: str = Field(default="customer", max_length=32)
    owner_id: str = Field(..., min_length=1, max_length=64)
    content: str = Field(..., min_length=1)
    scope: str = Field(default="long_term", max_length=32)
    metadata: dict[str, Any] = Field(default_factory=dict)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)


class RecallRequest(BaseModel):
    """检索记忆请求。"""

    query: str = Field(..., min_length=1)
    owner_id: str | None = Field(default=None, max_length=64)
    top_k: int = Field(default=3, ge=1, le=50)


class MemoryItemOut(BaseModel):
    """记忆检索结果条目（兼容不同实现的返回字段）。"""

    model_config = ConfigDict(extra="allow")

    content: str = ""
    score: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


__all__ = ["MemoryOut", "RememberRequest", "RecallRequest", "MemoryItemOut"]
