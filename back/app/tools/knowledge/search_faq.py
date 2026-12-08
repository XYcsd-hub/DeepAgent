"""工具：检索常见问题（只读）。

优先走 RAG 知识库（FAQ 文档），检索不到时回退内置 FAQ 库。
"""

from __future__ import annotations

import logging
from typing import Any

from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)


@tool(
    name="search_faq",
    description=(
        "检索常见问题 FAQ：修改地址、退款到账、物流不更新、转人工、会员升级、开发票、取消订单等。"
        "返回最匹配的问题与标准答案，用于快速回答高频咨询。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "用户问题或关键词，例如 退款多久到账"},
            "top_k": {"type": "integer", "description": "返回条数，默认 3"},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
    permission="knowledge:read",
    risk_level="low",
    tags=["knowledge", "faq", "read", "rag"],
)
def search_faq(query: str, top_k: int = 3) -> dict[str, Any]:
    """检索 FAQ。"""
    top_k = max(1, min(int(top_k or 3), 10))
    results: list[dict[str, Any]] = []
    source = "builtin"
    try:
        from app.rag.rag_service import rag_service

        candidates = rag_service.search(query, top_k=max(top_k * 2, 5))
        for item in candidates:
            metadata = item.get("metadata") or {}
            if metadata.get("type") not in {None, "faq"}:
                continue
            results.append(
                {
                    "question": metadata.get("title") or item.get("source"),
                    "answer": item.get("content", ""),
                    "category": metadata.get("category", "常见问题"),
                    "score": round(float(item.get("score", 0)), 4),
                    "source": item.get("source", "rag"),
                }
            )
        if results:
            source = "rag"
    except Exception as exc:  # noqa: BLE001
        logger.warning("search_faq RAG 检索失败，使用内置 FAQ: %s", exc)

    if not results:
        for item in demo_data.search_faqs(query, top_k=top_k):
            results.append(
                {
                    "question": item.get("question"),
                    "answer": item.get("answer"),
                    "category": item.get("category"),
                    "score": item.get("score", 0),
                    "source": "builtin",
                }
            )

    results = results[:top_k]
    return {
        "query": query,
        "total": len(results),
        "results": results,
        "answer_hint": (
            results[0]["answer"]
            if results
            else "暂时没有匹配的常见问题，可以转人工客服进一步咨询。"
        ),
        "source": source,
    }
