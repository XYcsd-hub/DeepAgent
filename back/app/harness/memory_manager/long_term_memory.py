"""
长期记忆：把文本内容向量化后写入 Milvus，Milvus 不可用时降级为内存向量检索。

embedding 使用确定性 hash 向量（默认 1024 维、归一化），不依赖外部模型，保证离线可用；
元数据包含 owner_type / owner_id / importance，用于按属主过滤检索。
模块内部还维护一份本地兜底数据，即使 Milvus 与 CollectionManager 内存都不可用也能检索。

核心功能：
1. embed_text()：把文本分词后映射为确定性归一化向量。
2. add()：写入一条长期记忆（元数据 + 向量），返回统一记录结构。
3. delete()：按文档 ID 删除 Milvus 与本地兜底中的记忆。
4. search()：按语义相似度检索，支持 owner_id 过滤与本地余弦兜底、去重排序。
5. count() / stats()：统计记忆数量与集合信息（优先 Milvus，失败回退本地）。
6. clear()：清空本地兜底数据（测试隔离用）。

核心流程：
1. 文本向量化（embed_text）
生成确定性向量
按中英文分词规则切分文本，对每个词做 blake2b 哈希映射到指定维度并累加带符号权重，最后做 L2 归一化返回向量。

2. 记忆写入（LongTermMemory.add）
写入向量库与本地兜底
规范化 owner_type、owner_id、importance 等元数据并调用 embed_text 生成向量，优先经 CollectionManager.insert 写入 Milvus，失败时记录警告，同时把记录存入本地兜底字典并返回统一记录结构。

3. 记忆删除（LongTermMemory.delete）
移除向量与本地记录
非空 doc_id 会尝试经 CollectionManager.delete 从 Milvus 删除，并同步从本地兜底字典弹出，任一成功即返回 True。

4. 记忆检索（LongTermMemory.search）
融合检索并排序
优先调用 CollectionManager.search 获取结果并按 owner_id 过滤，数量不足时补充本地兜底的余弦相似度计算，再按内容去重保留高分项并降序截取 top_k。

5. 统计与清理（LongTermMemory.count / stats / clear）
查看与重置状态
count 优先返回 Milvus 计数，失败或为零时回退本地兜底数量；stats 输出集合名、维度与数量；clear 清空本地兜底数据。
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import threading
import uuid
from typing import Any

from app.core.config import settings
from app.database.milvus.collection_manager import CollectionManager

logger = logging.getLogger(__name__)

# 分词正则：匹配单个中文字符或连续英文数字下划线串
_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z0-9_]+")
# 长期记忆集合名后缀
_COLLECTION_SUFFIX = "_memory"


# 把文本转换为确定性归一化向量（离线可用，无需模型）
def embed_text(text: str, dim: int | None = None) -> list[float]:
    """把文本转换为确定性归一化向量（离线可用，无需模型）。"""
    # 维度优先取参数，其次读取配置，最后默认 1024
    dim = int(dim or getattr(settings, "embedding_dim", 1024) or 1024)
    vector = [0.0] * dim
    tokens = _TOKEN_RE.findall(str(text or "").lower())
    # 空文本直接返回零向量
    if not tokens:
        return vector
    # 对每个词做 hash，映射到向量的某个维度并累加带符号权重
    for token in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=16).digest()
        index = int.from_bytes(digest[:8], "big") % dim
        sign = 1.0 if digest[8] % 2 == 0 else -1.0
        weight = 1.0 + digest[9] / 255.0
        vector[index] += sign * weight
    # 做 L2 归一化，便于后续用余弦相似度比较
    norm = math.sqrt(sum(value * value for value in vector))
    if norm:
        vector = [value / norm for value in vector]
    return vector


# 计算两个向量的余弦相似度
def _cosine(a: list[float], b: list[float]) -> float:
    """余弦相似度。"""
    # 任一向量为空或维度不一致时相似度为 0
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    # 零向量无法归一化，直接返回 0
    if not norm_a or not norm_b:
        return 0.0
    return dot / (norm_a * norm_b)


# 兼容 Milvus 返回 JSON 字符串的元数据
def _parse_metadata(metadata: Any) -> dict[str, Any]:
    """兼容 Milvus 返回 JSON 字符串的元数据。"""
    if isinstance(metadata, dict):
        return metadata
    if isinstance(metadata, str):
        try:
            value = json.loads(metadata)
            # 解析结果必须是字典，否则原样包在 raw 字段里
            return value if isinstance(value, dict) else {"raw": metadata}
        except json.JSONDecodeError:
            return {"raw": metadata}
    return {}


# 长期向量记忆管理器（Milvus 优先，本地向量兜底）
class LongTermMemory:
    """长期向量记忆（Milvus / 内存向量）。"""

    # 初始化集合名、向量维度、Milvus 管理器与本地兜底存储
    def __init__(self, collection_name: str | None = None) -> None:
        base = str(getattr(settings, "milvus_collection", "customer_service_knowledge"))
        self.collection_name = collection_name or f"{base}{_COLLECTION_SUFFIX}"
        self.dimension = int(getattr(settings, "embedding_dim", 1024) or 1024)
        self._manager = CollectionManager(self.collection_name)
        self._lock = threading.RLock()
        # 本地兜底：即使 Milvus 与 CollectionManager 内存都不可用也能检索
        self._local: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ 写入
    # 写入一条长期记忆并返回统一记录
    def add(
        self,
        owner_type: str,
        owner_id: str,
        content: str,
        *,
        metadata: dict[str, Any] | None = None,
        importance: float = 0.5,
        memory_id: int | None = None,
    ) -> dict[str, Any]:
        """写入一条长期记忆并返回记录。"""
        content = str(content or "")
        # 规范化元数据的属主字段与重要度，并合并调用方附加字段
        meta = {
            "owner_type": str(owner_type or "customer"),
            "owner_id": str(owner_id or ""),
            "importance": float(importance or 0.5),
            **dict(metadata or {}),
        }
        if memory_id is not None:
            meta["memory_id"] = memory_id
        vector = embed_text(content, self.dimension)
        ids: list[str] = []
        # 优先写入 Milvus，失败时记录警告并走本地兜底
        try:
            ids = self._manager.insert([content], [vector], [meta])
        except Exception as exc:  # pragma: no cover - 依赖 Milvus
            logger.warning("长期记忆向量写入失败，使用本地兜底: %s", exc)
        # 以 Milvus 返回的 ID 为准，否则生成随机 ID
        doc_id = str(ids[0]) if ids else uuid.uuid4().hex
        # 同步保存到本地兜底字典（线程安全）
        with self._lock:
            self._local[doc_id] = {
                "id": doc_id,
                "content": content,
                "metadata": meta,
                "vector": vector,
            }
        return {
            "id": doc_id,
            "embedding_id": doc_id,
            "content": content,
            "owner_type": meta["owner_type"],
            "owner_id": meta["owner_id"],
            "importance": meta["importance"],
            "metadata": meta,
        }

    # 删除一条长期记忆
    def delete(self, doc_id: str) -> bool:
        """删除一条长期记忆。"""
        doc_id = str(doc_id or "")
        # 空 ID 无需删除
        if not doc_id:
            return False
        removed = False
        # 尝试从 Milvus 删除
        try:
            self._manager.delete([doc_id])
            removed = True
        except Exception as exc:  # pragma: no cover
            logger.warning("长期记忆删除失败: %s", exc)
        # 同时清理本地兜底，任一成功即视为删除成功
        with self._lock:
            if self._local.pop(doc_id, None) is not None:
                removed = True
        return removed

    # ------------------------------------------------------------------ 检索
    # 按语义相似度检索长期记忆，可按 owner_id 过滤
    def search(
        self, query: str, owner_id: str | None = None, top_k: int = 3
    ) -> list[dict[str, Any]]:
        """按语义相似度检索长期记忆，可按 owner_id 过滤。"""
        top_k = max(1, int(top_k or 3))
        vector = embed_text(query, self.dimension)
        # 需要按属主过滤时扩大召回范围，过滤后仍能凑够 top_k
        fetch_k = max(top_k * 4, top_k) if owner_id else top_k
        results: list[dict[str, Any]] = []
        # 优先使用 Milvus 检索
        try:
            raw = self._manager.search(vector, top_k=fetch_k)
            for item in raw or []:
                meta = _parse_metadata(item.get("metadata"))
                # 按 owner_id 过滤非本属主的记忆
                if owner_id and str(meta.get("owner_id")) != str(owner_id):
                    continue
                results.append(
                    {
                        "id": str(item.get("id") or ""),
                        "content": str(item.get("text") or ""),
                        "score": round(float(item.get("score") or 0.0), 4),
                        "metadata": meta,
                        "source": "long_term",
                    }
                )
        except Exception as exc:  # pragma: no cover - 依赖 Milvus
            logger.warning("长期记忆检索失败，使用本地兜底: %s", exc)

        # 结果不足时补充本地兜底的余弦相似度检索
        if len(results) < top_k:
            with self._lock:
                local_items = list(self._local.values())
            for item in local_items:
                meta = item.get("metadata") or {}
                if owner_id and str(meta.get("owner_id")) != str(owner_id):
                    continue
                score = _cosine(vector, item.get("vector") or [])
                results.append(
                    {
                        "id": item["id"],
                        "content": item["content"],
                        "score": round(score, 4),
                        "metadata": meta,
                        "source": "long_term",
                    }
                )

        # 按内容去重（保留分数最高的一条），再按分数降序截断
        deduped: dict[str, dict[str, Any]] = {}
        for item in results:
            key = item["content"]
            existing = deduped.get(key)
            if existing is None or item["score"] > existing["score"]:
                deduped[key] = item
        ordered = sorted(deduped.values(), key=lambda item: item["score"], reverse=True)
        return ordered[:top_k]

    # 统计长期记忆条数（优先 Milvus）
    def count(self) -> int:
        """长期记忆条数（优先 Milvus 统计）。"""
        # Milvus 有数据时直接返回其计数
        try:
            count = int(self._manager.count())
            if count:
                return count
        except Exception:  # pragma: no cover
            pass
        # 否则回退到本地兜底条数
        with self._lock:
            return len(self._local)

    # 长期记忆统计信息
    def stats(self) -> dict[str, Any]:
        """长期记忆统计。"""
        return {
            "collection": self.collection_name,
            "dimension": self.dimension,
            "count": self.count(),
        }

    # 清空本地兜底数据（测试隔离用）
    def clear(self) -> None:
        """清空本地兜底数据（测试隔离用）。"""
        with self._lock:
            self._local.clear()


# 全局单例
long_term_memory = LongTermMemory()
