"""工单规则分类器：订单 / 物流 / 退款 / 投诉 / 账户 / 其他。

核心业务流程：
1. 若调用方显式指定了非 other/unknown 的类型，直接采用并赋予最高置信度。
2. 否则拼接标题与描述，按各类型关键词命中数量打分，取命中最多的一类。
3. 根据类型映射优先级：投诉与退款为高优先级，其余为普通优先级。

不依赖 LLM，保证离线可用；调用方可在命中规则后再用 LLM 增强。

核心流程：
1. 显式类型优先（classify_ticket）
采用调用方指定分类
若 explicit_type 存在且不属于 other/unknown，直接返回该类型、置信度 1.0 及对应默认优先级。

2. 关键词匹配（CATEGORY_KEYWORDS）
规则打分分类
拼接标题与描述，遍历订单、物流、退款、投诉、账户各类型关键词表统计命中数量，取命中最多的一类。

3. 置信度与优先级计算（PRIORITY_BY_TYPE）
生成分类结果
按命中关键词数量估算置信度（命中 3 个及以上为 1.0），并按类型映射优先级（投诉与退款为高优先级，其余普通）。
"""

from __future__ import annotations

from app.core.constants import TicketPriority

# 各工单类型的关键词规则表
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "order": ("订单", "改单", "取消订单", "收货地址", "商品", "下单"),
    "logistics": ("物流", "快递", "运单", "包裹", "配送", "签收", "发货", "承运商"),
    "refund": ("退款", "退货", "售后", "退款进度", "到账"),
    "complaint": ("投诉", "态度", "服务差", "举报", "赔偿", "辱骂"),
    "account": ("会员", "积分", "账号", "手机号", "实名", "登录"),
}

# 按工单类型映射默认优先级
PRIORITY_BY_TYPE: dict[str, str] = {
    "complaint": TicketPriority.HIGH,
    "refund": TicketPriority.HIGH,
}


# 根据标题与描述推断工单类型与优先级
def classify_ticket(
    title: str, description: str, explicit_type: str | None = None
) -> dict:
    """根据标题与描述推断工单类型与优先级。

    显式传入非 other/unknown 的类型时直接采用，置信度为 1。
    """
    # 显式类型优先，无需再做关键词匹配
    if explicit_type and explicit_type not in {"", "other", "unknown"}:
        return {
            "ticket_type": str(explicit_type),
            "priority": PRIORITY_BY_TYPE.get(str(explicit_type), TicketPriority.NORMAL),
            "confidence": 1.0,
            "matched_keywords": [],
        }

    # 拼接标题和描述作为待分类文本
    text = f"{title or ''} {description or ''}"
    best_type = "other"
    best_hits: list[str] = []
    for ticket_type, words in CATEGORY_KEYWORDS.items():
        hits = [word for word in words if word in text]
        # 命中关键词更多者胜出
        if len(hits) > len(best_hits):
            best_type, best_hits = ticket_type, hits

    return {
        "ticket_type": best_type,
        "priority": PRIORITY_BY_TYPE.get(best_type, TicketPriority.NORMAL),
        # 置信度按命中数量估算：命中 3 个及以上即达到 1.0
        "confidence": round(min(1.0, len(best_hits) / 3), 2) if best_hits else 0.0,
        "matched_keywords": best_hits,
    }


__all__ = ["CATEGORY_KEYWORDS", "classify_ticket"]
