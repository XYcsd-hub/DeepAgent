"""RAG 上下文构建：把检索结果拼装成带引用的上下文字符串。

供 Agent 提示词与知识问答接口复用，控制总字符数并保留来源信息。
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)


class ContextBuilder:
    """检索上下文拼装器。"""

    def __init__(
        self,
        max_chars: int | None = None,
        max_chunks: int | None = None,
    ) -> None:
        self.max_chars = int(max_chars or getattr(settings, "rag_max_context_chars", 6000) or 6000)
        self.max_chunks = int(max_chunks or getattr(settings, "rag_candidate_k", 10) or 10)

    def build(
        self, query: str, results: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """构建上下文字符串，返回 ``{"context", "sources", "used"}``。"""
        results = results or []
        lines: list[str] = []
        sources: list[dict[str, Any]] = []
        used = 0
        for index, item in enumerate(results[: self.max_chunks], start=1):
            content = (item.get("content") or "").strip()
            if not content:
                continue
            metadata = item.get("metadata") or {}
            title = metadata.get("title") or item.get("source") or f"知识片段{index}"
            source = item.get("source") or metadata.get("source") or "knowledge"
            block = f"[{index}] 《{title}》来源：{source}（相关度 {item.get('score', 0)}）\n{content}"
            if lines and sum(len(line) for line in lines) + len(block) > self.max_chars:
                break
            lines.append(block)
            sources.append(
                {
                    "index": index,
                    "title": title,
                    "source": source,
                    "score": item.get("score", 0.0),
                    "doc_id": item.get("doc_id") or metadata.get("doc_id"),
                }
            )
            used += 1
        context = "\n\n".join(lines)
        if len(context) > self.max_chars:
            context = context[: self.max_chars] + "\n...(上下文已截断)"
        return {
            "query": query,
            "context": context,
            "sources": sources,
            "used": used,
        }

    def format_prompt(self, query: str, results: list[dict[str, Any]] | None = None) -> str:
        """生成可直接拼进提示词的中文知识段落。"""
        built = self.build(query, results)
        if not built["context"]:
            return "（未检索到相关知识，请基于平台通用规则谨慎回答，并建议转人工核实。）"
        return f"以下是知识库检索结果，请优先据此回答：\n\n{built['context']}"


context_builder = ContextBuilder()
