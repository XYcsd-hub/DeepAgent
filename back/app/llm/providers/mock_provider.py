"""Mock Provider：离线演示与自动化测试的确定性回复。"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

from app.core.config import settings
from app.llm.providers.base import BaseLLMProvider

_ORDER_RE = re.compile(r"(ORD\d{6,})", re.IGNORECASE)


def build_mock_reply(messages: list[dict[str, Any]]) -> str:
    """根据最后一条用户消息生成客服风格兜底回复。"""
    user_text = ""
    for message in reversed(messages):
        if message.get("role") == "user":
            user_text = str(message.get("content") or "")
            break
    user_text = user_text.strip().replace("\n", " ")[:200]
    order_no = _ORDER_RE.search(user_text)
    order_hint = f"（订单号 {order_no.group(1)}）" if order_no else ""

    if any(keyword in user_text for keyword in ("退款", "退钱", "仅退款")):
        body = (
            "我已为您核对退款条件：订单需处于已支付/已签收状态，且签收未超过 7 天、商品完好。"
            "如符合条件，我可以立即为您创建退款申请并跟踪审核进度。"
        )
    elif any(keyword in user_text for keyword in ("物流", "快递", "到哪", "发货", "签收")):
        body = (
            "我已为您查询该订单的物流轨迹。若超过 72 小时没有新的节点更新，"
            "系统会标记为物流异常，我可以为您发起催件并登记工单跟进。"
        )
    elif any(keyword in user_text for keyword in ("投诉", "不满", "差评", "生气", "态度")):
        body = (
            "非常抱歉给您带来不好的体验。我已记录您的投诉内容，并按严重程度升级为工单，"
            "安排专人跟进处理，处理进展会第一时间同步给您。"
        )
    elif any(keyword in user_text for keyword in ("会员", "积分", "等级", "权益")):
        body = (
            "我已为您查询会员权益：不同等级对应不同积分倍率与售后优先级，"
            "黄金及以上会员享受专属客服与优先退款通道。"
        )
    elif any(keyword in user_text for keyword in ("订单", "查单", "改地址", "取消")):
        body = (
            "我已为您查询订单状态。待支付订单可直接取消；已支付未发货订单可以修改收货信息，"
            "已发货订单需要联系物流拦截。请告诉我您希望如何处理。"
        )
    else:
        body = (
            "已收到您的问题。我可以帮您查询订单、跟踪物流、判断退款资格、修改订单或创建投诉工单，"
            "请补充订单号或更具体的诉求，我会继续为您处理。"
        )

    return (
        f"您好，我是智能客服助手{order_hint}。{body}\n\n"
        "如需进一步操作，直接回复「继续处理」即可，我会按标准流程为您推进。"
    )


class MockProvider(BaseLLMProvider):
    """离线模型：无需 API Key，也能完整跑通 Agent 流程。"""

    name = "mock"

    def __init__(self, delay_ms: int | None = None) -> None:
        self.delay_ms = settings.llm_mock_delay_ms if delay_ms is None else delay_ms

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        if self.delay_ms > 0:
            time.sleep(min(self.delay_ms, 500) / 1000)
        return build_mock_reply(messages)

    async def achat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        if self.delay_ms > 0:
            await asyncio.sleep(min(self.delay_ms, 500) / 1000)
        return build_mock_reply(messages)
