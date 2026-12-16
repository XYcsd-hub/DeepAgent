"""工具：检索客服政策（只读）。

优先走 RAG 知识库（政策文档），检索不到时回退内置政策库，
保证离线环境也能回答退货、退款、物流赔付等政策问题。
输入：政策问题或关键词、可选分类与返回条数；输出：相关政策条目与回答提示。

核心流程：
1. 参数与权限校验（@tool / search_customer_policy）
校验查询条件
装饰器声明 query 为必填并设置 knowledge:read 权限与低风险。
函数将 top_k 限制在 1~10 之间，默认 3。

2. RAG 检索（rag_service.search）
优先知识库检索
尝试导入 rag_service 并多取候选结果，按 metadata.type 为 policy 与分类过滤。
命中时组装标题、分类、内容、匹配度并标记 source 为 rag。

3. 内置政策回退（demo_data.search_policies）
离线兜底
RAG 不可用或无结果时调用 demo_data.search_policies 做关键词匹配。
按分类进一步过滤，保留前 top_k 条结果。

4. 返回标准结果（search_customer_policy）
输出检索字典
返回 query、category、total、results、answer_hint 与 source。
answer_hint 取首条政策原文，无结果时给出转人工提示。
"""

from __future__ import annotations

import logging
from typing import Any

from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)


# 检索客服政策工具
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
    """检索客服政策。

    参数：
        query：政策问题或关键词（必填）。
        category：政策分类（可选，如 退货/退款/物流）。
        top_k：返回条数，默认 3，被限制在 1~10 之间。
    返回匹配政策列表、首条回答提示与数据来源（rag / builtin）。
    """
    # 限制返回条数范围
    top_k = max(1, min(int(top_k or 3), 10))
    results: list[dict[str, Any]] = []
    source = "builtin"
    try:
        # 优先尝试 RAG 知识库检索
        from app.rag.rag_service import rag_service

        # 多取一些候选，便于按类型与分类过滤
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

    # RAG 无结果时回退内置政策库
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
