"""知识库接口：knowledge_documents / knowledge_chunks 的文档管理、检索与统计。

实现了四个核心功能：
1. 文档管理：列出、上传、文本导入、更新与删除知识文档（正文变更会重建分块与向量索引）。
2. 知识检索：按查询文本检索知识库内容并返回匹配片段。
3. 统计信息：返回知识库文档与分块数量等统计结果。
4. 权限控制：读取类接口要求 knowledge:read，写入类接口要求 knowledge:write。

接口分组：
1. 文档接口：GET/POST /knowledge/documents、POST /knowledge/documents/upload、POST /knowledge/documents/text、PUT/DELETE /knowledge/documents/{doc_id}
2. 检索与统计：POST /knowledge/search、GET /knowledge/stats

核心流程：
1. 权限校验（KnowledgeReader / KnowledgeWriter）
接口权限控制
通过 require_permissions 依赖定义读写别名：读取接口要求 knowledge:read，写入接口要求 knowledge:write。

2. 文档管理（list_documents / upload_document / ingest_text / update_document / delete_document）
知识文档维护
校验读写权限后调用 knowledge_service：列出、解析上传文件或文本导入、更新（正文变更重建分块与向量索引）与删除文档。

3. 知识检索（search）
查询匹配片段
要求 knowledge:read 权限，接收 KnowledgeSearchRequest 并调用 knowledge_service.search 返回匹配片段。

4. 统计查询（stats）
知识库统计
要求 knowledge:read 权限，调用 knowledge_service.stats 返回文档与分块数量等统计结果。
"""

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

# 知识库读取权限依赖
KnowledgeReader = Annotated[User, Depends(require_permissions("knowledge:read"))]
# 知识库写入权限依赖
KnowledgeWriter = Annotated[User, Depends(require_permissions("knowledge:write"))]


# 知识文档列表接口
@router.get("/documents", summary="知识文档列表")
def list_documents(user: KnowledgeReader) -> dict[str, Any]:
    # 查询文档列表并附带总数
    items = knowledge_service.list_documents()
    return ok({"items": items, "total": len(items)})


# 上传知识文档接口：接收文件表单并导入知识库
@router.post("/documents/upload", summary="上传知识文档")
async def upload_document(
    user: KnowledgeWriter,
    file: UploadFile = File(..., description="知识文档（txt/md/pdf/json/csv，≤20MB）"),
    title: str | None = Form(default=None, description="文档标题"),
) -> dict[str, Any]:
    # 调用服务层解析文件、切分文本并写入索引
    result = await knowledge_service.ingest_upload(
        file,
        uploaded_by=user.id,
        title=title,
    )
    return ok(result)


# 文本导入知识库接口
@router.post("/documents/text", summary="文本导入知识库")
def ingest_text(payload: TextIngestRequest, user: KnowledgeWriter) -> dict[str, Any]:
    # 直接将请求中的文本内容导入知识库
    return ok(knowledge_service.ingest_text(payload, user_id=user.id))


# 更新知识文档接口
@router.put("/documents/{doc_id}", summary="更新知识文档")
def update_document(
    doc_id: str, payload: KnowledgeDocumentUpdate, user: KnowledgeWriter
) -> dict[str, Any]:
    """更新标题/正文/分类；正文变更会重建分块与向量索引。"""
    return ok(knowledge_service.update_document(doc_id, payload, user_id=user.id))


# 删除知识文档接口
@router.delete("/documents/{doc_id}", summary="删除知识文档")
def delete_document(doc_id: str, user: KnowledgeWriter) -> dict[str, Any]:
    return ok(knowledge_service.delete_document(doc_id))


# 知识检索接口
@router.post("/search", summary="知识检索")
def search(payload: KnowledgeSearchRequest, user: KnowledgeReader) -> dict[str, Any]:
    return ok(knowledge_service.search(payload))


# 知识库统计接口
@router.get("/stats", summary="知识库统计")
def stats(user: KnowledgeReader) -> dict[str, Any]:
    return ok(knowledge_service.stats())


__all__ = ["router"]
