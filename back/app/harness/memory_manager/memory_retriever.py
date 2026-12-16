"""
记忆检索：向量语义检索 + 关键词兜底，去重融合排序后返回。

Milvus 不可用时由 ``LongTermMemory`` 自动降级内存向量；
数据库不可用时仅使用向量结果，任何异常都只记录 warning。

核心功能：
1. bind()：绑定 MemoryManager，用于访问画像与摘要等本地记忆。
2. retrieve()：向量检索优先，结果不足时补充关键词检索，去重并按分数降序返回。
3. keyword_search()：在长期记忆本地副本、画像、摘要中做关键词重合度检索。
4. _keyword_score()：基于分词命中率与整句命中加分计算关键词相关度（0~1）。

核心流程：
1. 检索器初始化与绑定（MemoryRetriever.bind）
关联记忆管理器
保存长期记忆依赖，通过 bind 接收 MemoryManager 引用，用于访问画像与摘要等本地记忆。

2. 向量检索（MemoryRetriever.retrieve）
优先语义召回
空查询直接返回空列表，否则先调用 long_term.search 按 owner_id 过滤检索，异常时记录 warning 并继续。

3. 关键词补充检索（MemoryRetriever.keyword_search）
扩展本地召回与融合排序
向量结果数量不足 top_k 时，在长期记忆本地副本、画像字典与摘要文本中计算关键词分数，按分数降序返回，最终在 retrieve 中按内容去重保留高分项并截取 top_k。

4. 关键词评分（MemoryRetriever._keyword_score）
计算文本相关度
对查询分词后统计查询词在目标文本中的命中比例，整句命中时额外加分并限制上限为 1.0。
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.harness.memory_manager.long_term_memory import long_term_memory

logger = logging.getLogger(__name__)

# 分词正则：匹配单个中文字符或连续英文数字下划线串
_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z0-9_]+")


# 记忆检索器：融合向量检索与关键词检索
class MemoryRetriever:
    """记忆检索器：融合向量检索与关键词检索。"""

    # 初始化长期记忆依赖、绑定的管理器与告警标记
    def __init__(self, long_term: Any | None = None) -> None:
        self._long_term = long_term or long_term_memory
        self._manager: Any | None = None
        self._db_warned = False

    # 绑定 MemoryManager，用于检索画像/摘要等本地记忆
    def bind(self, manager: Any) -> None:
        """绑定 MemoryManager，用于检索画像/摘要等本地记忆。"""
        self._manager = manager

    # ------------------------------------------------------------------ 检索
    # 按查询语句检索记忆（向量优先，关键词补充）
    def retrieve(
        self, query: str, owner_id: str | None = None, top_k: int = 3
    ) -> list[dict[str, Any]]:
        """按查询语句检索记忆（向量优先，关键词补充）。"""
        query = str(query or "").strip()
        top_k = max(1, int(top_k or 3))
        # 空查询直接返回空列表
        if not query:
            return []

        results: list[dict[str, Any]] = []
        # 第一步：向量语义检索
        try:
            results.extend(
                self._long_term.search(query, owner_id=owner_id, top_k=top_k)
            )
        except Exception as exc:  # pragma: no cover - 长期记忆降级
            logger.warning("长期记忆检索失败: %s", exc)

        # 第二步：向量结果不足时补充关键词检索
        if len(results) < top_k:
            try:
                results.extend(
                    self.keyword_search(query, owner_id=owner_id, limit=top_k * 5)
                )
            except Exception as exc:  # pragma: no cover
                logger.warning("记忆关键词检索失败: %s", exc)

        # 按内容去重，保留分数较高的那条，再按分数降序截断
        deduped: dict[str, dict[str, Any]] = {}
        for item in results:
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            existing = deduped.get(content)
            if existing is None or float(item.get("score") or 0) > float(
                existing.get("score") or 0
            ):
                deduped[content] = item
        ordered = sorted(
            deduped.values(), key=lambda item: float(item.get("score") or 0), reverse=True
        )
        return ordered[:top_k]

    # 在本地长期记忆副本中做关键词检索
    def keyword_search(
        self, query: str, owner_id: str | None = None, limit: int = 30
    ) -> list[dict[str, Any]]:
        """在本地长期记忆副本中做关键词检索（无 memories 表，不查数据库）。"""
        query = str(query or "").strip()
        if not query:
            return []
        limit = max(1, int(limit or 1))
        local = getattr(self._long_term, "_local", {}) or {}
        results: list[dict[str, Any]] = []
        # 遍历长期记忆本地副本，按 owner_id 过滤并计算关键词分数
        for item in list(local.values()):
            metadata = item.get("metadata") or {}
            item_owner = str(metadata.get("owner_id") or "")
            if owner_id is not None and item_owner != str(owner_id):
                continue
            content = str(item.get("content") or "")
            if not content:
                continue
            score = self._keyword_score(query, content)
            if score <= 0:
                continue
            results.append(
                {
                    "id": str(item.get("id") or ""),
                    "content": content,
                    "score": round(score, 4),
                    "owner_id": item_owner or None,
                    "scope": str(metadata.get("scope") or "long_term"),
                    "metadata": metadata,
                    "source": "keyword",
                }
            )

        # 画像与摘要记忆不在 long_term._local 中，需要从 MemoryManager 读取
        manager = self._manager
        if manager is not None:
            # 检索画像记忆：把字典序列化为文本后计算关键词分数
            profile_items = getattr(getattr(manager, "profile", None), "_local", {}) or {}
            for key, value in list(profile_items.items()):
                if owner_id is not None and str(key) != str(owner_id):
                    continue
                content = json.dumps(value, ensure_ascii=False, default=str)
                score = self._keyword_score(query, content)
                if score <= 0:
                    continue
                results.append(
                    {
                        "id": None,
                        "content": content,
                        "score": round(score, 4),
                        "owner_id": str(key),
                        "scope": "profile",
                        "metadata": {"owner_id": str(key)},
                        "source": "keyword",
                    }
                )
            # 检索摘要记忆：直接使用摘要文本计算关键词分数
            summary_items = getattr(getattr(manager, "summary", None), "_local", {}) or {}
            for key, text in list(summary_items.items()):
                if owner_id is not None and str(key) != str(owner_id):
                    continue
                content = str(text or "")
                score = self._keyword_score(query, content)
                if score <= 0:
                    continue
                results.append(
                    {
                        "id": None,
                        "content": content,
                        "score": round(score, 4),
                        "owner_id": str(key),
                        "scope": "summary",
                        "metadata": {"session_id": str(key)},
                        "source": "keyword",
                    }
                )

        # 统一按分数降序并截取前 limit 条
        results.sort(key=lambda item: float(item.get("score") or 0), reverse=True)
        return results[:limit]

    # ------------------------------------------------------------------ 内部
    # 计算关键词重合度（0~1）
    @staticmethod
    def _keyword_score(query: str, text: str) -> float:
        """计算关键词重合度（0~1）。"""
        query_tokens = set(_TOKEN_RE.findall(str(query or "").lower()))
        # 查询没有有效分词时返回 0
        if not query_tokens:
            return 0.0
        text_lower = str(text or "").lower()
        # 统计命中的查询词比例
        hits = sum(1 for token in query_tokens if token in text_lower)
        score = hits / len(query_tokens)
        # 整句完全命中时额外加分，上限 1.0
        if str(query or "").lower() in text_lower:
            score = min(1.0, score + 0.2)
        return score


# 全局单例
memory_retriever = MemoryRetriever()
