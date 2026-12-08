"""工单规则分类器：订单 / 物流 / 退款 / 投诉 / 账户 / 其他。

不依赖 LLM，保证离线可用；调用方可在命中规则后再用 LLM 增强。
"""

from __future__ import annotations

from app.core.constants import TicketPriority

CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "order": ("订单", "改单", "取消订单", "收货地址", "商品", "下单"),
    "logistics": ("物流", "快递", "运单", "包裹", "配送", "签收", "发货", "承运商"),
    "refund": ("退款", "退货", "售后", "退款进度", "到账"),
    "complaint": ("投诉", "态度", "服务差", "举报", "赔偿", "辱骂"),
    "account": ("会员", "积分", "账号", "手机号", "实名", "登录"),
}

PRIORITY_BY_TYPE: dict[str, str] = {
    "complaint": TicketPriority.HIGH,
    "refund": TicketPriority.HIGH,
}


def classify_ticket(
    title: str, description: str, explicit_type: str | None = None
) -> dict:
    """根据标题与描述推断工单类型与优先级。

    显式传入非 other/unknown 的类型时直接采用，置信度为 1。
    """
    if explicit_type and explicit_type not in {"", "other", "unknown"}:
        return {
            "ticket_type": str(explicit_type),
            "priority": PRIORITY_BY_TYPE.get(str(explicit_type), TicketPriority.NORMAL),
            "confidence": 1.0,
            "matched_keywords": [],
        }

    text = f"{title or ''} {description or ''}"
    best_type = "other"
    best_hits: list[str] = []
    for ticket_type, words in CATEGORY_KEYWORDS.items():
        hits = [word for word in words if word in text]
        if len(hits) > len(best_hits):
            best_type, best_hits = ticket_type, hits

    return {
        "ticket_type": best_type,
        "priority": PRIORITY_BY_TYPE.get(best_type, TicketPriority.NORMAL),
        "confidence": round(min(1.0, len(best_hits) / 3), 2) if best_hits else 0.0,
        "matched_keywords": best_hits,
    }


__all__ = ["CATEGORY_KEYWORDS", "classify_ticket"]
