"""记忆接口：查询长期记忆、写入/召回长期记忆、删除记忆记录。

24 表规范中没有 memories 表：短期/摘要/画像使用 Redis，长期记忆使用 Milvus
（不可用时内存向量兜底）。
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.core.constants import Roles
from app.core.exceptions import NotFoundError
from app.core.response import ok
from app.database.postgres.models import User
from app.dependencies import require_roles
from app.schemas.memory import MemoryOut, RecallRequest, RememberRequest

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/memory", tags=["记忆管理"])

MemoryReader = Annotated[User, Depends(require_roles(*Roles.STAFF))]
MemoryWriter = Annotated[User, Depends(require_roles(*Roles.STAFF))]


def _memory_manager() -> Any:
    for module_path in ("app.harness.memory_manager", "app.harness.memory_manager.memory_manager"):
        try:
            module = __import__(module_path, fromlist=["memory_manager"])
            manager = getattr(module, "memory_manager", None)
            if manager is not None:
                return manager
        except Exception:
            continue
    return None


@router.get("/{owner_id}", summary="记忆列表")
def list_memory(
    owner_id: str,
    user: MemoryReader,
    scope: str | None = Query(default=None, description="记忆范围"),
    limit: int = Query(default=50, ge=1, le=500, description="返回条数"),
) -> dict[str, Any]:
    manager = _memory_manager()
    if manager is None or not hasattr(manager, "list_memories"):
        return ok([])
    try:
        items = manager.list_memories(owner_id=owner_id, limit=limit)
        if scope:
            items = [item for item in items if item.get("scope") == scope]
        return ok([MemoryOut.model_validate(item) for item in items])
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("查询记忆列表失败，返回空数据: %s", exc)
        return ok([])


@router.post("/remember", summary="写入长期记忆")
def remember(payload: RememberRequest, user: MemoryWriter) -> dict[str, Any]:
    manager = _memory_manager()
    if manager is None or not hasattr(manager, "remember"):
        return ok(
            {
                "success": False,
                "degraded": True,
                "error": "记忆管理器（memory_manager）尚未就绪",
            }
        )
    try:
        result = manager.remember(
            payload.owner_type,
            payload.owner_id,
            payload.content,
            scope=payload.scope,
            metadata=payload.metadata,
            importance=payload.importance,
        )
        return ok(result)
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("写入记忆失败: %s", exc)
        return ok(
            {
                "success": False,
                "degraded": True,
                "error": f"{type(exc).__name__}: {exc}",
            }
        )


@router.post("/recall", summary="召回记忆")
def recall(payload: RecallRequest, user: MemoryReader) -> dict[str, Any]:
    manager = _memory_manager()
    if manager is None or not hasattr(manager, "recall"):
        return ok([])
    try:
        results = manager.recall(
            payload.query, owner_id=payload.owner_id, top_k=payload.top_k
        )
        return ok(list(results or []))
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("召回记忆失败，返回空数据: %s", exc)
        return ok([])


@router.delete("/{memory_id}", summary="删除记忆")
def delete_memory(memory_id: str, user: MemoryWriter) -> dict[str, Any]:
    manager = _memory_manager()
    if manager is None or not hasattr(manager, "delete"):
        raise NotFoundError(f"记忆不存在: {memory_id}")
    try:
        deleted = bool(manager.delete(memory_id))
        if not deleted:
            raise NotFoundError(f"记忆不存在: {memory_id}")
        return ok({"id": memory_id, "deleted": True})
    except NotFoundError:
        raise
    except Exception as exc:  # pragma: no cover - 依赖环境
        logger.warning("删除记忆失败: %s", exc)
        return ok(
            {
                "id": memory_id,
                "deleted": False,
                "degraded": True,
                "error": f"{type(exc).__name__}: {exc}",
            }
        )


__all__ = ["router"]
