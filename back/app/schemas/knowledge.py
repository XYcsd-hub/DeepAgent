"""知识库相关的请求/响应数据结构。

定义知识文档输出、文本导入、文档更新、检索请求、检索结果与知识库统计等模型。

核心流程：
1. 文档输出（DocumentOut）
序列化知识文档
允许额外字段，包含 id、title、source、content、chunk_count 与 metadata，兼容不同 RAG 实现返回的文档结构。

2. 文本导入与字段统一（TextIngestRequest）
接收导入文本
提供 text 与 content 两个可选字段（均至少 1 字符）及 title、metadata；模型校验器 _fill_text 在 text 缺失时用 content 回填，二者都为空时抛出错误。

3. 文档更新校验（KnowledgeDocumentUpdate）
约束可更新字段
禁止额外字段（extra="forbid"），title、content、category 均可选但最短 1 字符；模型校验器 _require_field 要求至少显式设置其中一个字段。

4. 检索请求与结果（KnowledgeSearchRequest / KnowledgeSearchResult）
承载检索调用
检索请求要求 query 非空，可选 top_k（1~50）与 filters；检索结果包含 content、score、source 与 metadata，并允许额外字段。

5. 统计输出（KnowledgeStatsOut）
返回知识库概览
包含 document_count、chunk_count 与 collection，允许额外字段以兼容扩展统计信息。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


# 知识文档输出
class DocumentOut(BaseModel):
    """知识文档结构（字段随 RAG 实现浮动，允许额外字段）。"""

    # 允许额外字段，兼容 RAG 实现返回的不同结构
    model_config = ConfigDict(extra="allow")

    id: str | None = None
    title: str | None = None
    source: str | None = None
    content: str | None = None
    # 文档切分后的分块数量
    chunk_count: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


# 文本导入请求
class TextIngestRequest(BaseModel):
    """文本导入请求。

    兼容 ``text`` 与更直观的 ``content`` 两种字段名（前端表单使用 content）。
    """

    text: str | None = Field(default=None, min_length=1)
    content: str | None = Field(default=None, min_length=1)
    title: str | None = Field(default=None, max_length=255)
    metadata: dict[str, Any] = Field(default_factory=dict)

    # 模型校验：统一 text 与 content 字段，至少提供一个
    @model_validator(mode="after")
    def _fill_text(self) -> "TextIngestRequest":
        if not self.text and self.content:
            self.text = self.content
        if not self.text:
            raise ValueError("text 或 content 至少提供一个")
        return self


# 知识文档更新请求
class KnowledgeDocumentUpdate(BaseModel):
    """知识文档更新请求：至少提供一项，正文变更会重建索引。"""

    # 禁止额外字段，避免传入未定义属性
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1)
    category: str | None = Field(default=None, min_length=1, max_length=100)

    # 模型校验：至少有一个可更新字段被显式设置
    @model_validator(mode="after")
    def _require_field(self) -> "KnowledgeDocumentUpdate":
        if not self.model_fields_set:
            raise ValueError("至少提供 title、content、category 之一")
        return self


# 知识检索请求
class KnowledgeSearchRequest(BaseModel):
    """知识检索请求。"""

    # 检索查询语句
    query: str = Field(..., min_length=1)
    # 返回条数，留空使用全局配置
    top_k: int | None = Field(default=None, ge=1, le=50)
    filters: dict[str, Any] | None = None


# 知识检索结果条目
class KnowledgeSearchResult(BaseModel):
    """知识检索结果条目。"""

    model_config = ConfigDict(extra="allow")

    content: str = ""
    # 相似度得分
    score: float | None = None
    source: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


# 知识库统计输出
class KnowledgeStatsOut(BaseModel):
    """知识库统计结构。"""

    model_config = ConfigDict(extra="allow")

    document_count: int = 0
    chunk_count: int = 0
    collection: str | None = None


__all__ = [
    "DocumentOut",
    "TextIngestRequest",
    "KnowledgeDocumentUpdate",
    "KnowledgeSearchRequest",
    "KnowledgeSearchResult",
    "KnowledgeStatsOut",
]
