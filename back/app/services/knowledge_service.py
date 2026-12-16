"""知识库服务：knowledge_categories / knowledge_documents / knowledge_chunks。

RAGService 负责解析、切分、向量索引与检索；本服务负责把文档与文本块
持久化到 PostgreSQL 的 24 张规范表，并以数据库作为文档管理的主数据源。

核心功能：
1. 文档管理：文档列表查询、上传/文本入库、删除与更新（重建 RAG 索引并替换分块）。
2. 入库持久化：把 RAG 切分结果写入 knowledge_documents 与 knowledge_chunks。
3. 知识检索：调用 RAGService 检索知识，服务不可用时返回 degraded 标记。
4. 知识统计：统计文档数与分块数，失败时返回降级数据。

核心流程：
1. 文档列表查询（list_documents / _document_out）
读取知识文档
优先从 knowledge_documents 分页读取并附带分类与分块数量，数据库异常时回退到 RAGService 内存文档列表。

2. 知识入库（ingest_text / ingest_upload / _persist_ingest）
写入文档与分块
文本或上传文件交由 RAGService 解析切分，随后把结果写入 knowledge_documents 与 knowledge_chunks；上传时校验后缀、20MB 大小限制并落盘。

3. 文档更新（update_document）
重建索引并替换分块
校验标题与内容后先调用 RAGService.ingest_text 重建索引，再在事务中更新文档、删除并重建分块，成功后清理旧 RAG 索引，失败则回滚并删除新索引。

4. 文档删除（delete_document / _rag_doc_id_of）
同步清理数据与索引
解析数字 ID 删除数据库文档（级联分块），并通过 file_path 或分块元数据解析 RAG 文档 ID 后清理向量索引。

5. 检索与统计（search / stats）
提供检索与统计
调用 RAGService.search 返回检索结果，RAG 不可用或异常时返回 degraded 标记；统计 knowledge_documents 与 knowledge_chunks 数量，失败时返回降级数据。
"""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import delete, func, select

from app.core.config import settings
from app.core.exceptions import BusinessError, NotFoundError, ValidationError
from app.database.postgres.connection import session_scope
from app.database.postgres.models import (
    KnowledgeCategory,
    KnowledgeChunk,
    KnowledgeDocument,
)
from app.schemas.knowledge import (
    DocumentOut,
    KnowledgeDocumentUpdate,
    KnowledgeSearchRequest,
    TextIngestRequest,
)

logger = logging.getLogger(__name__)

# 单个上传文件的最大字节数（20MB）
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
# 允许上传的文件后缀集合
ALLOWED_SUFFIXES = {".txt", ".md", ".pdf", ".json", ".csv"}
# 文件名非法字符过滤正则（保留中文、字母、数字与常见符号）
_SAFE_NAME = re.compile(r"[^0-9A-Za-z一-龥._-]+")


# 延迟加载 RAG 服务单例（兼容两种导入路径）
def _rag_service() -> Any:
    try:
        from app.rag.rag_service import rag_service

        return rag_service
    except Exception:
        try:
            from app.rag import rag_service

            return rag_service
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("RAGService 尚不可用: %s", exc)
            return None


# ---------------------------------------------------------------------------
# 数据库持久化
# ---------------------------------------------------------------------------
# 按名称获取或创建知识分类，返回分类 ID
def _get_or_create_category(session: Any, name: str | None) -> int:
    category_name = (name or "默认分类").strip()[:100] or "默认分类"
    category = session.execute(
        select(KnowledgeCategory).where(
            KnowledgeCategory.category_name == category_name,
            KnowledgeCategory.parent_id.is_(None),
        )
    ).scalar_one_or_none()
    # 不存在时新建顶级分类
    if category is None:
        category = KnowledgeCategory(category_name=category_name, status=1)
        session.add(category)
        session.flush()
    return category.id


# 把 RAG 入库结果持久化到知识文档与分块表
def _persist_ingest(
    result: dict[str, Any],
    *,
    text: str,
    metadata: dict[str, Any],
    user_id: int | None = None,
    file_name: str | None = None,
    file_path: str | None = None,
    file_type: str | None = None,
) -> int | None:
    """把 RAG 入库结果写入 knowledge_documents / knowledge_chunks。"""
    if not result.get("ingested") or not result.get("doc_id"):
        return None
    try:
        with session_scope() as session:
            category_id = _get_or_create_category(session, metadata.get("category"))
            document = KnowledgeDocument(
                category_id=category_id,
                title=str(result.get("title") or metadata.get("title") or "未命名知识")[:200],
                content=text,
                file_name=(file_name or metadata.get("filename") or None),
                file_path=(file_path or f"rag:{result['doc_id']}")[:500],
                file_type=(file_type or metadata.get("content_type") or "text")[:30],
                version=1,
                status="published",
                created_by=user_id,
                updated_by=user_id,
            )
            session.add(document)
            session.flush()
            # 逐个写入 RAG 切分后的文本块
            for chunk in result.get("chunks") or []:
                session.add(
                    KnowledgeChunk(
                        document_id=document.id,
                        chunk_index=int(chunk.get("chunk_index", 0)),
                        chunk_content=chunk.get("content", ""),
                        vector_id=chunk.get("vector_id"),
                        token_count=chunk.get("token_count"),
                        extra_metadata={
                            "rag_doc_id": result.get("doc_id"),
                            "source": result.get("source"),
                            "title": result.get("title"),
                        },
                    )
                )
            return document.id
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("知识文档落库失败（RAG 索引仍可用）: %s", exc)
        return None


# 统计指定文档的文本块数量
def _chunk_count(session: Any, document_id: int) -> int:
    return int(
        session.execute(
            select(func.count(KnowledgeChunk.id)).where(
                KnowledgeChunk.document_id == document_id
            )
        ).scalar_one()
    )


# 解析文档对应的 RAG 索引文档 ID
def _rag_doc_id_of(session: Any, document: KnowledgeDocument) -> str | None:
    """解析文档对应的 RAG 索引文档 ID。"""
    # 优先从 file_path 的 rag: 前缀中解析
    if document.file_path and document.file_path.startswith("rag:"):
        return document.file_path[4:]
    # 回退到首个分块的元数据中读取
    first_chunk = session.execute(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.document_id == document.id)
        .limit(1)
    ).scalar_one_or_none()
    if first_chunk is not None and first_chunk.extra_metadata:
        return first_chunk.extra_metadata.get("rag_doc_id")
    return None


# 把知识文档 ORM 对象转换为输出字典
def _document_out(session: Any, document: KnowledgeDocument) -> dict[str, Any]:
    category = (
        session.get(KnowledgeCategory, document.category_id)
        if document.category_id is not None
        else None
    )
    return {
        "id": str(document.id),
        "title": document.title,
        "source": document.file_name or "knowledge",
        "content": document.content,
        "chunk_count": _chunk_count(session, document.id),
        "category_id": document.category_id,
        "category": category.category_name if category is not None else None,
        "file_name": document.file_name,
        "file_path": document.file_path,
        "file_type": document.file_type,
        "version": document.version,
        "status": document.status,
        "created_by": document.created_by,
        "created_at": document.created_at,
        "updated_at": document.updated_at,
        "metadata": {
            "category": category.category_name if category is not None else None,
            "file_type": document.file_type,
            "version": document.version,
            "status": document.status,
        },
    }


# ---------------------------------------------------------------------------
# 文档
# ---------------------------------------------------------------------------
# 查询全部知识文档列表（数据库优先，失败时回退 RAG 内存数据）
def list_documents() -> list[dict[str, Any]]:
    try:
        with session_scope() as session:
            documents = list(
                session.execute(
                    select(KnowledgeDocument).order_by(KnowledgeDocument.id.desc())
                )
                .scalars()
                .all()
            )
            return [_document_out(session, document) for document in documents]
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("查询知识文档失败，回退 RAG 内存数据: %s", exc)

    # 数据库不可用时尝试读取 RAG 服务内存中的文档
    service = _rag_service()
    if service is None or not hasattr(service, "list_documents"):
        return []
    try:
        return [DocumentOut.model_validate(item).model_dump() for item in (service.list_documents() or [])]
    except Exception as exc:  # pragma: no cover
        logger.warning("RAG 文档列表读取失败: %s", exc)
        return []


# 文本入库知识库
def ingest_text(
    payload: TextIngestRequest, *, user_id: int | None = None
) -> dict[str, Any]:
    service = _rag_service()
    metadata = dict(payload.metadata or {})
    if payload.title:
        metadata.setdefault("title", payload.title)
    # RAG 服务不可用时返回降级结果
    if service is None or not hasattr(service, "ingest_text"):
        return {
            "success": False,
            "degraded": True,
            "error": "RAG 服务尚未就绪",
            "title": payload.title,
        }
    try:
        result = service.ingest_text(payload.text, metadata)
        document_id = _persist_ingest(
            result,
            text=payload.text or "",
            metadata=metadata,
            user_id=user_id,
        )
        return {
            "success": True,
            "document_id": document_id,
            "db_persisted": document_id is not None,
            "result": result,
        }
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("文本导入知识库失败: %s", exc)
        return {
            "success": False,
            "degraded": True,
            "error": f"{type(exc).__name__}: {exc}",
            "title": payload.title,
        }


# 清理上传文件名中的非法字符并限制长度
def _safe_filename(filename: str | None) -> str:
    name = Path(filename or "upload.txt").name
    name = _SAFE_NAME.sub("_", name).strip("._") or "upload.txt"
    return name[:120]


# 接收并处理上传的知识文件
async def ingest_upload(
    file: UploadFile, *, uploaded_by: int | None = None, title: str | None = None
) -> dict[str, Any]:
    """接收上传文件：校验后缀/大小 -> 落盘 -> RAG 入库 + PostgreSQL 持久化。"""
    suffix = Path(file.filename or "").suffix.lower()
    # 校验文件后缀
    if suffix not in ALLOWED_SUFFIXES:
        raise ValidationError(
            f"不支持的文件类型 {suffix or '(无后缀)'}，仅支持 "
            + " / ".join(sorted(ALLOWED_SUFFIXES))
        )

    content = await file.read()
    # 校验文件大小与是否为空
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValidationError("文件大小超过 20MB 限制")
    if not content:
        raise ValidationError("上传文件为空")

    # 准备上传目录
    upload_dir = Path(settings.knowledge_path) / "uploads"
    try:
        upload_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:  # pragma: no cover - 文件系统
        logger.warning("创建知识库上传目录失败: %s", exc)
        raise ValidationError(f"无法创建上传目录: {exc}") from exc

    # 生成安全文件名并落盘
    safe_name = _safe_filename(file.filename)
    stored_name = f"{time.strftime('%Y%m%d%H%M%S')}_{safe_name}"
    target = upload_dir / stored_name
    try:
        target.write_bytes(content)
    except OSError as exc:  # pragma: no cover - 文件系统
        logger.warning("保存上传文件失败: %s", exc)
        raise ValidationError(f"保存上传文件失败: {exc}") from exc

    metadata: dict[str, Any] = {
        "filename": safe_name,
        "stored_name": stored_name,
        "content_type": file.content_type,
        "size": len(content),
    }
    if title:
        metadata["title"] = title

    # RAG 服务不可用时保留已落盘文件并返回降级状态
    service = _rag_service()
    if service is None or not hasattr(service, "ingest_file"):
        return {
            "success": False,
            "degraded": True,
            "error": "RAG 服务尚未就绪，文件已保存但未入库",
            "filename": safe_name,
            "path": str(target),
        }
    try:
        result = service.ingest_file(str(target), metadata)
        document_id = _persist_ingest(
            result,
            text=result.get("text") or "",
            metadata=metadata,
            user_id=uploaded_by,
            file_name=safe_name,
            file_path=str(target),
            file_type=suffix.lstrip("."),
        )
        return {
            "success": True,
            "document_id": document_id,
            "db_persisted": document_id is not None,
            "filename": safe_name,
            "stored_name": stored_name,
            "path": str(target),
            "size": len(content),
            "result": result,
        }
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("文件入库失败: %s", exc)
        return {
            "success": False,
            "degraded": True,
            "error": f"{type(exc).__name__}: {exc}",
            "filename": safe_name,
            "path": str(target),
        }


# 删除知识文档及其 RAG 索引
def delete_document(doc_id: str) -> dict[str, Any]:
    """删除知识文档：PostgreSQL 级联删除 chunks，同时清理 RAG 索引。"""
    rag_doc_id: str | None = None
    deleted = False
    # 尝试把 doc_id 解析为数字主键
    try:
        numeric_id = int(doc_id)
    except (TypeError, ValueError):
        numeric_id = None

    # 数字 ID 时删除数据库记录；否则视为纯 RAG 文档 ID
    if numeric_id is not None:
        try:
            with session_scope() as session:
                document = session.get(KnowledgeDocument, numeric_id)
                if document is not None:
                    rag_doc_id = _rag_doc_id_of(session, document)
                    session.delete(document)
                    deleted = True
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("删除知识文档失败 %s: %s", doc_id, exc)
            return {
                "doc_id": doc_id,
                "deleted": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
    else:
        rag_doc_id = doc_id

    # 同步清理 RAG 向量索引
    service = _rag_service()
    rag_deleted = False
    if service is not None and rag_doc_id and hasattr(service, "delete_document"):
        try:
            rag_deleted = bool(service.delete_document(rag_doc_id))
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("删除 RAG 文档失败 %s: %s", rag_doc_id, exc)
    return {
        "doc_id": doc_id,
        "deleted": deleted or rag_deleted,
        "db_deleted": deleted,
        "rag_deleted": rag_deleted,
    }


# 更新知识文档（重建索引 + 替换分块）
def update_document(
    doc_id: str,
    payload: KnowledgeDocumentUpdate,
    *,
    user_id: int | None = None,
) -> dict[str, Any]:
    """更新知识文档：重建 RAG 索引 -> 替换数据库分块 -> 清理旧索引。

    先完成新索引与数据库更新，成功后再删除旧索引；任一步失败都会保留旧数据。
    """
    try:
        numeric_id = int(doc_id)
    except (TypeError, ValueError) as exc:
        raise NotFoundError(f"知识文档不存在: {doc_id}") from exc

    # 读取旧文档信息，作为未传字段的默认值
    with session_scope() as session:
        document = session.get(KnowledgeDocument, numeric_id)
        if document is None:
            raise NotFoundError(f"知识文档不存在: {doc_id}")
        old_rag_doc_id = _rag_doc_id_of(session, document)
        old_title = document.title or ""
        old_content = document.content or ""
        old_category_id = document.category_id
        old_file_name = document.file_name
        old_file_type = document.file_type
        old_category = (
            session.get(KnowledgeCategory, old_category_id)
            if old_category_id is not None
            else None
        )
        old_category_name = old_category.category_name if old_category else None

    title = (payload.title if payload.title is not None else old_title).strip()
    content = (payload.content if payload.content is not None else old_content).strip()
    # 校验标题与内容不能为空
    if not title:
        raise ValidationError("文档标题不能为空")
    if not content:
        raise ValidationError("文档内容不能为空")

    # 解析新分类名称
    if payload.category is not None:
        category_name = payload.category.strip()
        if not category_name:
            raise ValidationError("文档分类不能为空")
    else:
        category_name = old_category_name or ""

    service = _rag_service()
    if service is None or not hasattr(service, "ingest_text"):
        raise BusinessError("RAG 服务尚未就绪，无法更新知识文档")

    # 先重建新的 RAG 索引
    result = service.ingest_text(
        content,
        {
            "title": title,
            "category": category_name,
            "source": old_file_name or "knowledge",
            "type": old_file_type or "text",
            "content_type": "text",
        },
    )
    if not result.get("ingested") or not result.get("doc_id"):
        raise BusinessError("知识文档重建索引失败")

    new_rag_doc_id = str(result["doc_id"])
    # 再替换数据库文档与分块；失败时回滚并删除新索引
    try:
        with session_scope() as session:
            document = session.get(KnowledgeDocument, numeric_id)
            if document is None:
                raise NotFoundError(f"知识文档不存在: {doc_id}")
            if payload.category is not None:
                document.category_id = _get_or_create_category(session, category_name)
            document.title = title[:200]
            document.content = content
            document.version = int(document.version or 1) + 1
            document.updated_by = user_id
            document.file_path = f"rag:{new_rag_doc_id}"[:500]
            session.execute(
                delete(KnowledgeChunk).where(
                    KnowledgeChunk.document_id == document.id
                )
            )
            session.flush()
            for chunk in result.get("chunks") or []:
                session.add(
                    KnowledgeChunk(
                        document_id=document.id,
                        chunk_index=int(chunk.get("chunk_index", 0)),
                        chunk_content=chunk.get("content", ""),
                        vector_id=chunk.get("vector_id"),
                        token_count=chunk.get("token_count"),
                        extra_metadata={
                            "rag_doc_id": new_rag_doc_id,
                            "source": result.get("source"),
                            "title": title,
                        },
                    )
                )
    except Exception:
        if hasattr(service, "delete_document"):
            try:
                service.delete_document(new_rag_doc_id)
            except Exception as cleanup_exc:  # pragma: no cover - 依赖环境
                logger.warning("回滚新 RAG 索引失败 %s: %s", new_rag_doc_id, cleanup_exc)
        raise

    # 全部成功后再清理旧 RAG 索引
    if old_rag_doc_id and old_rag_doc_id != new_rag_doc_id:
        try:
            service.delete_document(old_rag_doc_id)
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("清理旧 RAG 索引失败 %s: %s", old_rag_doc_id, exc)

    # 读取并返回更新后的文档视图
    with session_scope() as session:
        document = session.get(KnowledgeDocument, numeric_id)
        if document is None:  # pragma: no cover - 并发删除
            raise NotFoundError(f"知识文档不存在: {doc_id}")
        document_out = _document_out(session, document)

    return {
        "success": True,
        "document_id": numeric_id,
        "rag_doc_id": new_rag_doc_id,
        "previous_rag_doc_id": old_rag_doc_id,
        "document": document_out,
    }


# 检索知识库
def search(payload: KnowledgeSearchRequest) -> dict[str, Any]:
    """检索知识库；RAG 不可用或异常时返回 degraded 标记而不是静默空数组。"""
    service = _rag_service()
    if service is None or not hasattr(service, "search"):
        return {
            "items": [],
            "degraded": True,
            "error": "知识检索服务不可用",
        }
    try:
        results = service.search(
            payload.query, top_k=payload.top_k, filters=payload.filters
        )
        return {"items": list(results or []), "degraded": False, "error": None}
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("知识检索失败: %s", exc)
        return {"items": [], "degraded": True, "error": str(exc)}


# 知识库统计信息
def stats() -> dict[str, Any]:
    try:
        with session_scope() as session:
            document_count = int(
                session.execute(
                    select(func.count(KnowledgeDocument.id))
                ).scalar_one()
            )
            chunk_count = int(
                session.execute(select(func.count(KnowledgeChunk.id))).scalar_one()
            )
        return {
            "document_count": document_count,
            "chunk_count": chunk_count,
            "collection": settings.milvus_collection,
            "source": "postgres",
        }
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("查询知识库统计失败: %s", exc)
        return {
            "document_count": 0,
            "chunk_count": 0,
            "degraded": True,
            "error": f"{type(exc).__name__}: {exc}",
        }


__all__ = [
    "MAX_UPLOAD_BYTES",
    "ALLOWED_SUFFIXES",
    "list_documents",
    "ingest_text",
    "ingest_upload",
    "delete_document",
    "search",
    "stats",
]
