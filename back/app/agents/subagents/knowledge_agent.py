"""客服知识子 Agent：政策与 FAQ 检索（RAG + 内置知识库兜底）。"""

from __future__ import annotations

import logging
from typing import Any

from app.agents.subagents import BaseSubAgent

logger = logging.getLogger(__name__)

_CATEGORY_HINTS = {
    "退货": ("退货", "无理由", "七天", "7天", "退回"),
    "退款": ("退款", "退钱", "到账", "多久退"),
    "物流": ("物流", "快递", "赔付", "丢件", "滞留"),
    "订单": ("订单", "改地址", "取消"),
    "会员": ("会员", "积分", "等级", "权益"),
    "发票": ("发票", "开票"),
    "工单": ("工单", "处理时效"),
}


class KnowledgeAgent(BaseSubAgent):
    """知识检索子 Agent。"""

    name = "knowledge"
    description = "检索平台客服政策与常见问题，为政策咨询提供依据"
    keywords = [
        "政策", "规则", "规定", "流程", "怎么", "如何", "怎么办", "能不能",
        "可以吗", "时效", "多久", "几天", "无理由", "退货", "发票", "常见问题",
        "faq", "条款", "赔付标准", "会员权益",
    ]
    tools = ["search_customer_policy", "search_faq"]

    async def handle(self, query: str, context: dict[str, Any]) -> dict[str, Any]:
        """同时检索政策与 FAQ，返回契约结构。"""
        category = self._category(query)
        results = self.run_tools(
            [
                ("search_customer_policy", {"query": query, "category": category, "top_k": 3}),
                ("search_faq", {"query": query, "top_k": 3}),
            ],
            context,
        )
        policy = self.first_data(results, "search_customer_policy")
        faq = self.first_data(results, "search_faq")
        # 政策命中度高时以政策为准，避免不相关的 FAQ 干扰回答
        policy_results = policy.get("results") or []
        faq_results = faq.get("results") or []
        policy_strong = bool(
            policy_results and float(policy_results[0].get("score") or 0) >= 0.5
        )
        if policy_strong:
            faq_results = []
            faq = {**faq, "results": [], "answer_hint": ""}
        summary = self._summary({**policy, "results": policy_results}, {**faq, "results": faq_results})
        data = {
            "policy": {**policy, "results": policy_results},
            "faq": {**faq, "results": faq_results},
            "answer_hint": policy.get("answer_hint") or faq.get("answer_hint") or "",
            "sources": [
                item.get("source")
                for item in policy_results + faq_results
                if item.get("source")
            ],
        }
        return self.build_response(summary, results, data)

    # ------------------------------------------------------------------ 辅助
    @staticmethod
    def _category(query: str) -> str | None:
        for category, words in _CATEGORY_HINTS.items():
            if any(word in (query or "") for word in words):
                return category
        return None

    def _summary(self, policy: dict[str, Any], faq: dict[str, Any]) -> str:
        parts: list[str] = []
        policy_results = policy.get("results") or []
        if policy_results:
            top = policy_results[0]
            parts.append(f"政策依据《{top.get('title')}》：{top.get('content')}")
        faq_results = faq.get("results") or []
        if faq_results:
            top = faq_results[0]
            parts.append(f"常见问题「{top.get('question')}」：{top.get('answer')}")
        if not parts:
            return (
                "没有检索到直接匹配的政策条款，建议转人工客服确认，"
                "或引导客户查看平台帮助中心。"
            )
        return "\n".join(parts)
