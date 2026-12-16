"""知识库分类、文档与分块模型。

对应 public.knowledge_categories / knowledge_documents / knowledge_chunks。

- KnowledgeCategory：支持 parent_id 自关联的分类树，同一父分类下分类名唯一。
- KnowledgeDocument：知识文档，归属分类，保存标题、正文、文件信息、版本、
  状态（默认 draft）及创建/更新人。
- KnowledgeChunk：文档拆分后的分块，随文档级联删除；文档内 chunk_index 唯一，
  vector_id 唯一并关联向量库（Milvus）中的向量记录，extra_metadata 映射到
  数据库 metadata 列（JSONB）。

核心流程：
1. 分类表映射（KnowledgeCategory）
映射 public.knowledge_categories
通过 parent_id 自关联外键构建分类树，记录分类名称、描述、排序值与状态，并约束同一父分类下分类名称唯一。

2. 文档表映射（KnowledgeDocument）
映射 public.knowledge_documents
关联分类并记录标题、正文、文件信息、版本号、状态及创建/更新人，为分类状态与创建人建立检索索引。

3. 分块表映射（KnowledgeChunk）
映射 public.knowledge_chunks
随文档级联删除，保存 chunk_index 顺序号、分块文本、token 数、Milvus 向量 ID，并将 extra_metadata 映射到数据库 metadata JSONB 列。

4. 约束与索引（__table_args__）
保障分块一致性
通过 document_id 与 chunk_index 唯一约束防止文档内分块重复，vector_id 唯一约束关联向量库记录，并建立文档、分类状态等检索索引。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base, TimestampMixin


# 知识库分类表模型
class KnowledgeCategory(Base, TimestampMixin):
    __tablename__ = "knowledge_categories"
    __table_args__ = (
        # 同一父分类下的分类名称唯一
        UniqueConstraint(
            "parent_id", "category_name", name="uq_knowledge_category_parent_name"
        ),
        Index("ix_knowledge_categories_parent_id", "parent_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 父分类 ID（自关联，顶级分类为空），父分类删除时置空
    parent_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("knowledge_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    # 分类名称
    category_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 排序值（越小越靠前）
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    # 状态: 1 启用 / 0 停用
    status: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


# 知识库文档表模型
class KnowledgeDocument(Base, TimestampMixin):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        # 按分类与状态、创建人检索的索引
        Index("ix_knowledge_documents_category_status", "category_id", "status"),
        Index("ix_knowledge_documents_created_by", "created_by"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 所属分类，分类删除时置空
    category_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("knowledge_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    # 文档标题
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # 文档正文内容
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 原始文件名
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 文件存储路径
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # 文件类型
    file_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # 文档版本号
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    # 文档状态，默认 draft
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="draft"
    )
    # 创建人，用户删除时置空
    created_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 最后更新人，用户删除时置空
    updated_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


# 知识库分块表模型
class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        # 同一文档内的分块序号唯一
        UniqueConstraint(
            "document_id", "chunk_index", name="uq_knowledge_chunks_document_index"
        ),
        # 关联向量库的向量 ID 唯一
        UniqueConstraint("vector_id", name="uq_knowledge_chunks_vector_id"),
        Index("ix_knowledge_chunks_document_id", "document_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 所属文档，随文档记录级联删除
    document_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("knowledge_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    # 分块在文档内的顺序号
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    # 分块文本内容
    chunk_content: Mapped[str] = mapped_column(Text, nullable=False)
    # 对应向量库（Milvus）中的向量记录 ID
    vector_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # 分块 token 数
    token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 扩展元数据（映射到数据库 metadata 列，JSONB）
    extra_metadata: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
