"""客服知识子 Agent：政策与 FAQ 检索（RAG + 内置知识库兜底）。

负责检索平台客服政策条款与常见问题，为政策咨询类问题提供回答依据。

核心功能：
1. 根据关键词把客户问题归类到退货/退款/物流/订单/会员/发票/工单等类别。
2. handle：同时检索政策与 FAQ，政策命中度高时优先采用政策结果。
3. _summary：把检索到的政策原文/FAQ 答案整理为中文摘要。

核心流程：
1. 问题分类（KnowledgeAgent._category）
推断政策类别
按 _CATEGORY_HINTS 的关键词把客户问题归类为退货、退款、物流、订单、会员、发票或工单。

2. 并行检索（KnowledgeAgent.handle）
调用政策与 FAQ 工具
通过 run_tools 同时调用 search_customer_policy（带 category 与 top_k=3）和 search_faq（top_k=3）。

3. 政策优先过滤（handle）
筛选可信结果
当政策首条命中得分不低于 0.5 时判定政策命中度高，清空 FAQ 结果避免干扰。

4. 结果汇总（_summary / build_response）
整理依据与来源
取首条政策条款与首条 FAQ 作为摘要依据，无命中时建议转人工；data 中返回 policy、faq、answer_hint 与 sources。
"""

from __future__ import annotations

import logging
from typing import Any

from app.agents.subagents import BaseSubAgent

logger = logging.getLogger(__name__)

# 分类提示词：类别 -> 触发关键词
_CATEGORY_HINTS = {
    "退货": ("退货", "无理由", "七天", "7天", "退回"),
    "退款": ("退款", "退钱", "到账", "多久退"),
    "物流": ("物流", "快递", "赔付", "丢件", "滞留"),
    "订单": ("订单", "改地址", "取消"),
    "会员": ("会员", "积分", "等级", "权益"),
    "发票": ("发票", "开票"),
    "工单": ("工单", "处理时效"),
}


# 知识检索子 Agent
class KnowledgeAgent(BaseSubAgent):
    """知识检索子 Agent。"""

    # 子 Agent 名称
    name = "knowledge"
    # 能力描述
    description = "检索平台客服政策与常见问题，为政策咨询提供依据"
    # 业务域关键词
    keywords = [
        "政策", "规则", "规定", "流程", "怎么", "如何", "怎么办", "能不能",
        "可以吗", "时效", "多久", "几天", "无理由", "退货", "发票", "常见问题",
        "faq", "条款", "赔付标准", "会员权益",
    ]
    # 可调用工具列表
    tools = ["search_customer_policy", "search_faq"]

    # 同时检索政策与 FAQ 并汇总结果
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
        # 政策结果置信度高则清空 FAQ 结果
        if policy_strong:
            faq_results = []
            faq = {**faq, "results": [], "answer_hint": ""}
        summary = self._summary({**policy, "results": policy_results}, {**faq, "results": faq_results})
        data = {
            "policy": {**policy, "results": policy_results},
            "faq": {**faq, "results": faq_results},
            "answer_hint": policy.get("answer_hint") or faq.get("answer_hint") or "",
            # 收集所有命中的来源标识
            "sources": [
                item.get("source")
                for item in policy_results + faq_results
                if item.get("source")
            ],
        }
        return self.build_response(summary, results, data)

    # ------------------------------------------------------------------ 辅助
    # 根据关键词推断问题分类
    @staticmethod
    def _category(query: str) -> str | None:
        for category, words in _CATEGORY_HINTS.items():
            if any(word in (query or "") for word in words):
                return category
        return None

    # 汇总政策与 FAQ 检索结果
    def _summary(self, policy: dict[str, Any], faq: dict[str, Any]) -> str:
        parts: list[str] = []
        # 取命中的首条政策作为依据
        policy_results = policy.get("results") or []
        if policy_results:
            top = policy_results[0]
            parts.append(f"政策依据《{top.get('title')}》：{top.get('content')}")
        # 取命中的首条 FAQ 作为补充
        faq_results = faq.get("results") or []
        if faq_results:
            top = faq_results[0]
            parts.append(f"常见问题「{top.get('question')}」：{top.get('answer')}")
        # 均未命中时给出转人工建议
        if not parts:
            return (
                "没有检索到直接匹配的政策条款，建议转人工客服确认，"
                "或引导客户查看平台帮助中心。"
            )
        return "\n".join(parts)
