"""知识库接口：knowledge_documents / knowledge_chunks 的文档管理、检索与统计。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.core.response import ok
from app.database.postgres.models import User
from app.dependencies import require_permissions
from app.schemas.knowledge import (
    KnowledgeDocumentUpdate,
    KnowledgeSearchRequest,
    TextIngestRequest,
)
from app.services import knowledge_service

router = APIRouter(prefix="/knowledge", tags=["知识库"])

KnowledgeReader = Annotated[User, Depends(require_permissions("knowledge:read"))]
KnowledgeWriter = Annotated[User, Depends(require_permissions("knowledge:write"))]


@router.get("/documents", summary="知识文档列表")
def list_documents(user: KnowledgeReader) -> dict[str, Any]:
    items = knowledge_service.list_documents()
    return ok({"items": items, "total": len(items)})


@router.post("/documents/upload", summary="上传知识文档")
async def upload_document(
    user: KnowledgeWriter,
    file: UploadFile = File(..., description="知识文档（txt/md/pdf/json/csv，≤20MB）"),
    title: str | None = Form(default=None, description="文档标题"),
) -> dict[str, Any]:
    result = await knowledge_service.ingest_upload(
        file,
        uploaded_by=user.id,
        title=title,
    )
    return ok(result)


@router.post("/documents/text", summary="文本导入知识库")
def ingest_text(payload: TextIngestRequest, user: KnowledgeWriter) -> dict[str, Any]:
    return ok(knowledge_service.ingest_text(payload, user_id=user.id))


@router.put("/documents/{doc_id}", summary="更新知识文档")
def update_document(
    doc_id: str, payload: KnowledgeDocumentUpdate, user: KnowledgeWriter
) -> dict[str, Any]:
    """更新标题/正文/分类；正文变更会重建分块与向量索引。"""
    return ok(knowledge_service.update_document(doc_id, payload, user_id=user.id))


@router.delete("/documents/{doc_id}", summary="删除知识文档")
def delete_document(doc_id: str, user: KnowledgeWriter) -> dict[str, Any]:
    return ok(knowledge_service.delete_document(doc_id))


@router.post("/search", summary="知识检索")
def search(payload: KnowledgeSearchRequest, user: KnowledgeReader) -> dict[str, Any]:
    return ok(knowledge_service.search(payload))


@router.get("/stats", summary="知识库统计")
def stats(user: KnowledgeReader) -> dict[str, Any]:
    return ok(knowledge_service.stats())


__all__ = ["router"]
