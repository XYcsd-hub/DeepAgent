"""知识库服务：knowledge_categories / knowledge_documents / knowledge_chunks。

RAGService 负责解析、切分、向量索引与检索；本服务负责把文档与文本块
持久化到 PostgreSQL 的 24 张规范表，并以数据库作为文档管理的主数据源。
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

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_SUFFIXES = {".txt", ".md", ".pdf", ".json", ".csv"}
_SAFE_NAME = re.compile(r"[^0-9A-Za-z一-龥._-]+")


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
def _get_or_create_category(session: Any, name: str | None) -> int:
    category_name = (name or "默认分类").strip()[:100] or "默认分类"
    category = session.execute(
        select(KnowledgeCategory).where(
            KnowledgeCategory.category_name == category_name,
            KnowledgeCategory.parent_id.is_(None),
        )
    ).scalar_one_or_none()
    if category is None:
        category = KnowledgeCategory(category_name=category_name, status=1)
        session.add(category)
        session.flush()
    return category.id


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


def _chunk_count(session: Any, document_id: int) -> int:
    return int(
        session.execute(
            select(func.count(KnowledgeChunk.id)).where(
                KnowledgeChunk.document_id == document_id
            )
        ).scalar_one()
    )


def _rag_doc_id_of(session: Any, document: KnowledgeDocument) -> str | None:
    """解析文档对应的 RAG 索引文档 ID。"""
    if document.file_path and document.file_path.startswith("rag:"):
        return document.file_path[4:]
    first_chunk = session.execute(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.document_id == document.id)
        .limit(1)
    ).scalar_one_or_none()
    if first_chunk is not None and first_chunk.extra_metadata:
        return first_chunk.extra_metadata.get("rag_doc_id")
    return None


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

    service = _rag_service()
    if service is None or not hasattr(service, "list_documents"):
        return []
    try:
        return [DocumentOut.model_validate(item).model_dump() for item in (service.list_documents() or [])]
    except Exception as exc:  # pragma: no cover
        logger.warning("RAG 文档列表读取失败: %s", exc)
        return []


def ingest_text(
    payload: TextIngestRequest, *, user_id: int | None = None
) -> dict[str, Any]:
    service = _rag_service()
    metadata = dict(payload.metadata or {})
    if payload.title:
        metadata.setdefault("title", payload.title)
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


def _safe_filename(filename: str | None) -> str:
    name = Path(filename or "upload.txt").name
    name = _SAFE_NAME.sub("_", name).strip("._") or "upload.txt"
    return name[:120]


async def ingest_upload(
    file: UploadFile, *, uploaded_by: int | None = None, title: str | None = None
) -> dict[str, Any]:
    """接收上传文件：校验后缀/大小 -> 落盘 -> RAG 入库 + PostgreSQL 持久化。"""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValidationError(
            f"不支持的文件类型 {suffix or '(无后缀)'}，仅支持 "
            + " / ".join(sorted(ALLOWED_SUFFIXES))
        )

    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValidationError("文件大小超过 20MB 限制")
    if not content:
        raise ValidationError("上传文件为空")

    upload_dir = Path(settings.knowledge_path) / "uploads"
    try:
        upload_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:  # pragma: no cover - 文件系统
        logger.warning("创建知识库上传目录失败: %s", exc)
        raise ValidationError(f"无法创建上传目录: {exc}") from exc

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


def delete_document(doc_id: str) -> dict[str, Any]:
    """删除知识文档：PostgreSQL 级联删除 chunks，同时清理 RAG 索引。"""
    rag_doc_id: str | None = None
    deleted = False
    try:
        numeric_id = int(doc_id)
    except (TypeError, ValueError):
        numeric_id = None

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
    if not title:
        raise ValidationError("文档标题不能为空")
    if not content:
        raise ValidationError("文档内容不能为空")

    if payload.category is not None:
        category_name = payload.category.strip()
        if not category_name:
            raise ValidationError("文档分类不能为空")
    else:
        category_name = old_category_name or ""

    service = _rag_service()
    if service is None or not hasattr(service, "ingest_text"):
        raise BusinessError("RAG 服务尚未就绪，无法更新知识文档")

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

    if old_rag_doc_id and old_rag_doc_id != new_rag_doc_id:
        try:
            service.delete_document(old_rag_doc_id)
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.warning("清理旧 RAG 索引失败 %s: %s", old_rag_doc_id, exc)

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
