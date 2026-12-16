"""客服业务提示词：意图标签、回复模板与客服话术规范。

本模块集中维护中文客服场景的补充提示词、意图标签、意图到子 Agent 的
路由映射以及 LLM 不可用时使用的兜底话术，供提示词组装与降级逻辑复用。

核心功能：
1. 定义客服场景补充规范（CUSTOMER_SERVICE_PROMPT）与语气要求（TONE_GUIDE）。
2. 维护意图中文标签（INTENT_LABELS）与意图到子 Agent 名称的映射（INTENT_TO_AGENT）。
3. 提供各意图的兜底回复模板（FALLBACK_ANSWERS）。
4. 提供按意图组装客服提示词与读取兜底话术的辅助函数。

核心流程：
1. 定义客服规范（CUSTOMER_SERVICE_PROMPT）。
固定客服话术约束
声明语气、金额/时效表述、规则引用、转人工与情绪安抚等中文客服规范。

2. 维护意图映射（INTENT_LABELS / INTENT_TO_AGENT）。
映射意图标签与负责子 Agent
把意图编码映射为中文名称及对应子 Agent 名称，供提示词与路由复用。

3. 维护兜底话术（FALLBACK_ANSWERS / TONE_GUIDE）。
准备降级回复
为各意图预置中文兜底回复，并定义统一语气要求。

4. 组装客服提示词（build_customer_service_prompt）。
按意图拼接补充说明
拼接基础客服规范，识别到意图时追加意图说明，存在 extra 时追加额外约束。

5. 获取兜底话术（fallback_answer）。
返回对应意图回复
按意图编码从 FALLBACK_ANSWERS 取话术，未配置时回退到 general。
"""

from __future__ import annotations

# 客服场景补充规范提示词
CUSTOMER_SERVICE_PROMPT = """## 客服场景补充规范
- 你服务的是真实消费者，语气亲切、专业、简洁，不使用「亲」「宝宝」等过度营销称呼。
- 涉及金额时保留两位小数并注明币种（元）。
- 涉及时效时给出明确承诺：退款 1-3 个工作日、工单 4/24 小时响应。
- 涉及规则时引用平台政策原文要点，不自行扩大或缩小解释。
- 客户要求「转人工」时，说明已登记并给出人工客服时间（9:00-21:00）。
- 客户情绪激动时先安抚，再处理问题；不要重复追问已经提供过的信息。
"""

# 意图标签映射：意图编码 -> 中文名称
INTENT_LABELS: dict[str, str] = {
    "order_inquiry": "订单查询与修改",
    "payment_refund": "支付与退款",
    "logistics": "物流查询与异常",
    "complaint_ticket": "投诉与工单",
    "knowledge": "政策与常见问题",
    "account": "客户资料与会员",
    "general": "综合咨询",
}

# 意图路由映射：意图编码 -> 负责处理的子 Agent 名称
INTENT_TO_AGENT: dict[str, str] = {
    "order_inquiry": "order",
    "payment_refund": "payment",
    "logistics": "logistics",
    "complaint_ticket": "ticket",
    "knowledge": "knowledge",
    "account": "account",
    "general": "knowledge",
}

# 兜底回复模板（LLM 不可用或结果不足时使用）
FALLBACK_ANSWERS: dict[str, str] = {
    "order_inquiry": "我可以帮您查询订单状态、修改收货信息或取消未发货订单。请提供订单号，或告诉我下单手机号。",
    "payment_refund": "我可以帮您判断退款资格、提交退款申请或查询退款进度。请提供订单号或退款单号。",
    "logistics": "我可以帮您查询物流轨迹，物流超过 48 小时未更新可登记异常并催促承运商。请提供订单号或运单号。",
    "complaint_ticket": "非常抱歉给您带来不好的体验。请描述具体问题，我会记录投诉、分析原因并为您创建工单跟进。",
    "knowledge": "我可以帮您查询退货、退款、物流赔付、会员权益等平台政策。请告诉我具体想了解的问题。",
    "account": "我可以帮您查询客户资料与会员权益，也可以协助更新联系方式。请提供客户ID或手机号。",
    "general": "您好，我是智能客服助手。我可以帮您查询订单、跟踪物流、办理退款、处理投诉与工单，请告诉我具体问题。",
}

# 客服语气要求提示词
TONE_GUIDE = """语气要求：专业、真诚、简洁；先回应情绪，再给事实，最后给动作。"""


# 按意图组装客服补充提示词
def build_customer_service_prompt(*, intent: str | None = None, extra: str | None = None) -> str:
    """按意图组装客服补充提示词。"""
    sections = [CUSTOMER_SERVICE_PROMPT]
    # 识别到意图时追加意图说明，提示模型围绕该意图作答
    if intent:
        label = INTENT_LABELS.get(intent, intent)
        sections.append(f"当前识别到的客户意图：{label}（intent={intent}），请围绕该意图作答。")
    # 附加额外约束或补充说明
    if extra:
        sections.append(extra)
    return "\n\n".join(sections)


# 按意图获取兜底话术
def fallback_answer(intent: str) -> str:
    """按意图返回兜底话术。"""
    # 未配置该意图时回退到通用兜底回复
    return FALLBACK_ANSWERS.get(intent, FALLBACK_ANSWERS["general"])


# 模块导出列表
__all__ = [
    "CUSTOMER_SERVICE_PROMPT",
    "INTENT_LABELS",
    "INTENT_TO_AGENT",
    "FALLBACK_ANSWERS",
    "TONE_GUIDE",
    "build_customer_service_prompt",
    "fallback_answer",
]
