"""工具：检索客服政策（只读）。

优先走 RAG 知识库（政策文档），检索不到时回退内置政策库，
保证离线环境也能回答退货、退款、物流赔付等政策问题。
"""

from __future__ import annotations

import logging
from typing import Any

from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)


@tool(
    name="search_customer_policy",
    description=(
        "检索平台客服政策：退货规则、退款时效、物流异常赔付、订单修改、会员权益、工单时效。"
        "返回相关政策原文与匹配度，用于回答“能不能退”“多久到账”“怎么赔付”等政策问题。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "政策问题或关键词，例如 7天无理由退货"},
            "category": {"type": "string", "description": "政策分类：退货/退款/物流/订单/会员/工单"},
            "top_k": {"type": "integer", "description": "返回条数，默认 3"},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
    permission="knowledge:read",
    risk_level="low",
    tags=["knowledge", "policy", "read", "rag"],
)
def search_customer_policy(
    query: str, category: str | None = None, top_k: int = 3
) -> dict[str, Any]:
    """检索客服政策。"""
    top_k = max(1, min(int(top_k or 3), 10))
    results: list[dict[str, Any]] = []
    source = "builtin"
    try:
        from app.rag.rag_service import rag_service

        candidates = rag_service.search(query, top_k=max(top_k * 2, 5))
        for item in candidates:
            metadata = item.get("metadata") or {}
            if metadata.get("type") not in {None, "policy"}:
                continue
            if category and category not in str(metadata.get("category", "")):
                continue
            results.append(
                {
                    "title": metadata.get("title") or item.get("source"),
                    "category": metadata.get("category", category or "政策"),
                    "content": item.get("content", ""),
                    "score": round(float(item.get("score", 0)), 4),
                    "source": item.get("source", "rag"),
                }
            )
        if results:
            source = "rag"
    except Exception as exc:  # noqa: BLE001 - RAG 不可用时走内置政策
        logger.warning("search_customer_policy RAG 检索失败，使用内置政策: %s", exc)

    if not results:
        for item in demo_data.search_policies(query, top_k=top_k):
            if category and category not in f"{item.get('category', '')} {item.get('title', '')}":
                continue
            results.append(item)

    results = results[:top_k]
    return {
        "query": query,
        "category": category,
        "total": len(results),
        "results": results,
        "answer_hint": (
            results[0]["content"]
            if results
            else "未检索到相关政策，建议转人工客服确认，或查看平台帮助中心。"
        ),
        "source": source,
    }
