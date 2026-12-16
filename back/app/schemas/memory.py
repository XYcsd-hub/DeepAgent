"""记忆（Memory）相关的请求/响应数据结构。

定义记忆记录输出、长期记忆写入、记忆检索请求及检索结果条目模型。

核心流程：
1. 记忆记录输出（MemoryOut）
序列化数据库记忆
开启 from_attributes，输出 id、scope（默认 long_term）、owner_type/owner_id、memory_key、content、summary、embedding_id 与 importance（默认 0.5）。

2. 长期记忆写入（RememberRequest）
接收写入内容
要求 owner_id 非空（1~64 字符）与 content 非空，默认 scope 为 long_term，可携带 metadata 与限定在 0~1 的 importance。

3. 记忆检索请求（RecallRequest）
接收检索条件
要求 query 非空，可选 owner_id（最长 64 字符）与 top_k（默认 3，范围 1~50）。

4. 检索结果条目（MemoryItemOut）
返回检索命中项
允许额外字段，包含 content、score 与 metadata，兼容不同记忆实现的返回结构。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# 记忆记录输出
class MemoryOut(BaseModel):
    """数据库记忆记录结构。"""

    # 支持从 ORM 对象读取属性
    model_config = ConfigDict(from_attributes=True)

    id: str | int
    # 记忆范围：short_term/summary/long_term/profile
    scope: str = "long_term"
    # 归属类型（customer 等）与归属 ID
    owner_type: str = "customer"
    owner_id: str
    memory_key: str | None = None
    content: str = ""
    summary: str | None = None
    # 向量库中的嵌入 ID
    embedding_id: str | None = None
    # 重要程度，范围 0~1
    importance: float = 0.5
    created_at: datetime | None = None
    updated_at: datetime | None = None


# 写入长期记忆请求
class RememberRequest(BaseModel):
    """写入长期记忆请求。"""

    owner_type: str = Field(default="customer", max_length=32)
    owner_id: str = Field(..., min_length=1, max_length=64)
    content: str = Field(..., min_length=1)
    scope: str = Field(default="long_term", max_length=32)
    metadata: dict[str, Any] = Field(default_factory=dict)
    # 重要程度，范围 0~1
    importance: float = Field(default=0.5, ge=0.0, le=1.0)


# 检索记忆请求
class RecallRequest(BaseModel):
    """检索记忆请求。"""

    query: str = Field(..., min_length=1)
    owner_id: str | None = Field(default=None, max_length=64)
    # 返回条数
    top_k: int = Field(default=3, ge=1, le=50)


# 记忆检索结果条目
class MemoryItemOut(BaseModel):
    """记忆检索结果条目（兼容不同实现的返回字段）。"""

    model_config = ConfigDict(extra="allow")

    content: str = ""
    score: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


__all__ = ["MemoryOut", "RememberRequest", "RecallRequest", "MemoryItemOut"]
