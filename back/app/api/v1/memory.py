"""记忆接口：查询长期记忆、写入/召回长期记忆、删除记忆记录。

24 表规范中没有 memories 表：短期/摘要/画像使用 Redis，长期记忆使用 Milvus
（不可用时内存向量兜底）。

核心功能：
1. 记忆列表：按 owner_id 查询长期记忆，可按 scope 过滤。
2. 写入与召回：写入长期记忆，并按查询文本召回相关记忆。
3. 删除记忆：删除指定记忆记录，记录不存在时返回 404。
4. 降级容错：记忆管理器未就绪或调用异常时返回空数据/降级结果。

接口分组：
1. 记忆接口：GET /memory/{owner_id}、POST /memory/remember、POST /memory/recall、DELETE /memory/{memory_id}

核心流程：
1. 记忆管理器加载（_memory_manager）
延迟发现管理器实例
依次尝试导入 app.harness.memory_manager 等模块路径获取 memory_manager，全部不可用时返回 None 供调用方降级。

2. 记忆列表（list_memory）
按所有者查询
要求员工角色（MemoryReader），调用 manager.list_memories 并按 scope 过滤，管理器不可用或异常时降级返回空列表。

3. 写入与召回（remember / recall）
长期记忆读写
remember 校验 MemoryWriter 后调用 manager.remember 写入并返回结果；recall 校验 MemoryReader 后调用 manager.recall 按查询文本召回记忆。

4. 删除记忆（delete_memory）
删除指定记录
校验 MemoryWriter 后调用 manager.delete，记录不存在或管理器不可用时抛出 NotFoundError，其他异常降级返回错误标记。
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

# 记忆读取权限依赖：仅允许员工角色访问
MemoryReader = Annotated[User, Depends(require_roles(*Roles.STAFF))]
# 记忆写入权限依赖：仅允许员工角色访问
MemoryWriter = Annotated[User, Depends(require_roles(*Roles.STAFF))]


# 延迟加载全局记忆管理器，兼容多种模块导入路径
def _memory_manager() -> Any:
    # 依次尝试常见模块路径，找到可用的 memory_manager 实例
    for module_path in ("app.harness.memory_manager", "app.harness.memory_manager.memory_manager"):
        try:
            module = __import__(module_path, fromlist=["memory_manager"])
            manager = getattr(module, "memory_manager", None)
            if manager is not None:
                return manager
        except Exception:
            continue
    # 所有路径均不可用时返回 None，由调用方做降级处理
    return None


# 记忆列表接口
@router.get("/{owner_id}", summary="记忆列表")
def list_memory(
    owner_id: str,
    user: MemoryReader,
    scope: str | None = Query(default=None, description="记忆范围"),
    limit: int = Query(default=50, ge=1, le=500, description="返回条数"),
) -> dict[str, Any]:
    manager = _memory_manager()
    # 记忆管理器未就绪或缺少列表方法时直接返回空列表
    if manager is None or not hasattr(manager, "list_memories"):
        return ok([])
    try:
        items = manager.list_memories(owner_id=owner_id, limit=limit)
        # 指定 scope 时在内存中过滤结果
        if scope:
            items = [item for item in items if item.get("scope") == scope]
        return ok([MemoryOut.model_validate(item) for item in items])
    except Exception as exc:  # pragma: no cover - 依赖环境
        # 查询异常时记录告警并降级返回空数据
        logger.warning("查询记忆列表失败，返回空数据: %s", exc)
        return ok([])


# 写入长期记忆接口
@router.post("/remember", summary="写入长期记忆")
def remember(payload: RememberRequest, user: MemoryWriter) -> dict[str, Any]:
    manager = _memory_manager()
    # 记忆管理器不可用时返回降级标记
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
        # 写入异常时记录告警并返回降级结果
        logger.warning("写入记忆失败: %s", exc)
        return ok(
            {
                "success": False,
                "degraded": True,
                "error": f"{type(exc).__name__}: {exc}",
            }
        )


# 召回记忆接口
@router.post("/recall", summary="召回记忆")
def recall(payload: RecallRequest, user: MemoryReader) -> dict[str, Any]:
    manager = _memory_manager()
    # 记忆管理器未就绪或缺少召回方法时返回空列表
    if manager is None or not hasattr(manager, "recall"):
        return ok([])
    try:
        results = manager.recall(
            payload.query, owner_id=payload.owner_id, top_k=payload.top_k
        )
        return ok(list(results or []))
    except Exception as exc:  # pragma: no cover - 依赖环境
        # 召回异常时记录告警并降级返回空数据
        logger.warning("召回记忆失败，返回空数据: %s", exc)
        return ok([])


# 删除记忆接口
@router.delete("/{memory_id}", summary="删除记忆")
def delete_memory(memory_id: str, user: MemoryWriter) -> dict[str, Any]:
    manager = _memory_manager()
    # 记忆管理器不可用时视为记忆不存在
    if manager is None or not hasattr(manager, "delete"):
        raise NotFoundError(f"记忆不存在: {memory_id}")
    try:
        deleted = bool(manager.delete(memory_id))
        # 未删除任何记录说明目标记忆不存在
        if not deleted:
            raise NotFoundError(f"记忆不存在: {memory_id}")
        return ok({"id": memory_id, "deleted": True})
    except NotFoundError:
        # 404 异常直接向上抛出
        raise
    except Exception as exc:  # pragma: no cover - 依赖环境
        # 其他异常记录告警并返回降级结果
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
