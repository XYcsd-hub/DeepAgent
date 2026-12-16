"""工具：分析投诉原因（只读，需权限 complaint:read）。

基于规则引擎对投诉内容做分类、情感判断、严重程度评估、根因提取和处理建议，
返回结构化分析结果，供主控 Agent 组织回复与后续工单流转。
支持传入投诉单号（优先查数据库 complaints 表，查不到时回退 demo_data 演示数据）
或直接传入投诉内容；输出投诉类别、情感、严重程度、关键词、根因与建议动作。

核心流程：
1. 参数校验（analyze_complaint）
检查必要入参
校验 complaint_no 与 content 至少提供一个，缺少时返回 analyzed=False 的提示。
装饰器 @tool(permission="complaint:read", risk_level="low") 负责权限声明。

2. 查询投诉记录（analyze_complaint / session_scope / demo_data.find_complaint）
数据库优先、演示数据兜底
传入投诉单号时先在 complaints 表按单号与客户ID查询并转为字典。
数据库异常或未命中时回退 demo_data.find_complaint，标注 source 来源。

3. 规则分析（_detect_category / _detect_sentiment / _detect_severity / _extract_keywords / _root_causes）
多维度识别投诉特征
按关键词规则识别投诉类别，统计负面词判断情感，结合敏感词与严重词评估级别。
提取关键词、推断根因并按类别匹配建议动作，由 _summary 生成摘要。

4. 返回结构化结果（analyze_complaint）
统一输出分析字典
汇总投诉类别、中文标签、情感、严重程度、关键词、根因、建议动作与摘要。
返回包含 analyzed、source 等字段的 JSON 兼容字典。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Complaint
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)

# 投诉类别关键词规则
_CATEGORY_RULES: dict[str, tuple[str, ...]] = {
    "logistics": ("物流", "快递", "派送", "签收", "包裹", "运单", "滞留", "丢件", "破损"),
    "refund": ("退款", "退货", "退钱", "到账", "退款单"),
    "quality": ("质量", "损坏", "故障", "瑕疵", "亮点", "异响", "假货", "少件", "错发"),
    "service": ("客服", "态度", "响应", "服务", "不理", "敷衍", "投诉"),
    "invoice": ("发票", "开票", "税号"),
    "price": ("价格", "优惠券", "涨价", "差价", "活动"),
    "account": ("账号", "登录", "密码", "会员", "积分"),
}

# 负面情绪关键词
_NEGATIVE_WORDS = ("失望", "生气", "愤怒", "垃圾", "太差", "投诉", "骗", "不满", "无语", "恶劣", "恶心")
# 表示紧急升级的敏感词
_URGENT_WORDS = ("12315", "消协", "媒体", "曝光", "律师", "起诉", "报警", "欺诈", "监管")
# 表示问题严重或反复出现的关键词
_HIGH_WORDS = ("一直", "多次", "严重", "三天", "一周", "没人处理", "反复", "拖延")

# 各投诉类别对应的处理建议动作
_ACTIONS: dict[str, list[str]] = {
    "logistics": ["核实承运商轨迹并催促派送", "同步预计送达时间", "必要时按异常赔付标准补偿"],
    "refund": ["核实退款单状态", "加急审核或说明驳回原因", "明确到账时效"],
    "quality": ["引导客户提供照片/视频凭证", "安排补发、换货或退款", "登记质量问题反馈给品控"],
    "service": ["向客户致歉并复盘服务过程", "安排资深客服跟进", "必要时给予服务补偿"],
    "invoice": ["核实开票信息并重新开具", "说明电子发票下载路径"],
    "price": ["解释价格与优惠规则", "符合条件时补差价或发放优惠券"],
    "account": ["核实账号状态与登录方式", "引导重置密码或联系人工"],
    "other": ["进一步了解客户诉求", "转人工客服跟进"],
}


# 分析投诉原因工具
@tool(
    name="analyze_complaint",
    description=(
        "分析客户投诉：识别投诉类别、情感倾向、严重程度、关键词与根本原因，并给出处理建议。"
        "可传投诉内容或已有投诉单号；用于投诉受理与升级判断。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "complaint_no": {"type": "string", "description": "已有投诉单号，例如 CP202612010001"},
            "content": {"type": "string", "description": "客户投诉内容（没有投诉单号时传入）"},
            "order_no": {"type": "string", "description": "关联订单号"},
            "customer_id": {"type": "integer", "description": "客户ID"},
        },
        "additionalProperties": False,
    },
    permission="complaint:read",
    risk_level="low",
    tags=["complaint", "read", "analysis"],
)
def analyze_complaint(
    complaint_no: str | None = None,
    content: str | None = None,
    order_no: str | None = None,
    customer_id: int | None = None,
) -> dict[str, Any]:
    """分析投诉内容，返回结构化分析结果。

    参数：
        complaint_no：已有投诉单号（可选，传入时先查投诉记录）。
        content：客户投诉内容（可选，没有投诉单号时传入）。
        order_no：关联订单号（可选）。
        customer_id：客户ID（可选，用于校验投诉归属）。
    返回包含投诉类别、情感、严重程度、关键词、根因与处理建议的字典。
    """
    # 投诉单号与投诉内容至少提供一个，否则直接提示
    if not complaint_no and not content:
        return {
            "analyzed": False,
            "message": "请提供投诉内容或投诉单号，我来分析投诉原因。",
            "source": "demo",
        }

    record: dict[str, Any] | None = None
    # 传入投诉单号时，优先从数据库查询投诉记录
    if complaint_no:
        try:
            with session_scope() as session:
                # 按投诉单号查询，若传了客户ID则一并校验归属
                conditions = [Complaint.complaint_no == complaint_no.strip()]
                if customer_id is not None:
                    conditions.append(Complaint.customer_id == int(customer_id))
                complaint = (
                    session.execute(select(Complaint).where(*conditions))
                    .scalars()
                    .first()
                )
                if complaint is not None:
                    record = demo_data.complaint_to_dict(complaint)
                    record["source"] = "database"
        except Exception as exc:  # noqa: BLE001
            logger.warning("analyze_complaint 查询数据库失败，回退演示数据: %s", exc)
        # 数据库未命中时回退演示数据
        if record is None:
            demo = demo_data.find_complaint(
                complaint_no=complaint_no, customer_id=customer_id
            )
            if demo is not None:
                record = demo_data.complaint_to_dict(demo_data.as_object(demo))
                record["source"] = "demo"

    # 优先使用传入的投诉内容，否则取投诉记录中的原文
    text = content or (record or {}).get("complaint_content") or ""
    if not text:
        return {
            "analyzed": False,
            "message": "没有可分析的投诉内容，请补充客户原话。",
            "source": "demo",
        }

    # 逐项执行规则分析：分类、情感、严重程度、关键词与根因
    category = (record or {}).get("complaint_type") or _detect_category(text)
    sentiment = _detect_sentiment(text)
    severity = _detect_severity(text, sentiment)
    keywords = _extract_keywords(text)
    root_causes = _root_causes(category, text)
    # 汇总结构化分析结果
    result = {
        "analyzed": True,
        "complaint_no": complaint_no or (record or {}).get("complaint_no"),
        "order_no": order_no or (record or {}).get("order_no"),
        "customer_id": customer_id or (record or {}).get("customer_id"),
        "complaint_type": category,
        "category_label": {
            "logistics": "物流问题",
            "refund": "退款问题",
            "quality": "商品质量",
            "service": "服务态度",
            "invoice": "发票问题",
            "price": "价格活动",
            "account": "账号会员",
            "other": "其他",
        }.get(category, "其他"),
        "sentiment": sentiment,
        "severity": severity,
        "keywords": keywords,
        "root_causes": root_causes,
        "suggested_actions": _ACTIONS.get(category, _ACTIONS["other"]),
        "analysis_summary": _summary(category, sentiment, severity, root_causes),
        "source": (record or {}).get("source", "rule"),
    }
    return result


# 根据关键词命中数量判断投诉类别
def _detect_category(text: str) -> str:
    scores = {
        category: sum(1 for word in words if word in text)
        for category, words in _CATEGORY_RULES.items()
    }
    best = max(scores, key=lambda key: scores[key])
    return best if scores[best] > 0 else "other"


# 根据负面词命中数量判断客户情绪倾向
def _detect_sentiment(text: str) -> str:
    hits = sum(1 for word in _NEGATIVE_WORDS if word in text)
    if hits >= 2:
        return "angry"
    if hits == 1:
        return "negative"
    if any(word in text for word in ("谢谢", "感谢", "满意", "点赞")):
        return "positive"
    return "neutral"


# 结合敏感词、严重词与情绪判断投诉严重程度
def _detect_severity(text: str, sentiment: str) -> str:
    if any(word in text for word in _URGENT_WORDS):
        return "urgent"
    high_hits = sum(1 for word in _HIGH_WORDS if word in text)
    if high_hits >= 2 or sentiment == "angry":
        return "high"
    if sentiment == "negative":
        return "normal"
    return "low"


# 从投诉文本中提取关键词（类别词与引号内的短语）
def _extract_keywords(text: str) -> list[str]:
    keywords: list[str] = []
    for words in _CATEGORY_RULES.values():
        for word in words:
            if word in text and word not in keywords:
                keywords.append(word)
    quoted = re.findall(r"[“\"]([^”\"]{2,12})[”\"]", text)
    for item in quoted:
        if item not in keywords:
            keywords.append(item)
    return keywords[:8]


# 根据投诉类别推断可能的根本原因
def _root_causes(category: str, text: str) -> list[str]:
    mapping = {
        "logistics": ["包裹在转运/网点环节滞留", "承运商派送资源不足或异常未反馈", "异常件缺少主动预警机制"],
        "refund": ["退款审核流程耗时较长", "退款进度未及时同步客户", "客户对退款政策理解有偏差"],
        "quality": ["商品出厂质检未拦截问题", "运输过程防护不足导致损坏", "批次质量波动"],
        "service": ["客服响应时长超出承诺", "首次接触未有效安抚客户", "问题流转缺少负责人"],
        "invoice": ["开票信息传递有误", "发票系统出票延迟"],
        "price": ["活动规则展示不清晰", "优惠叠加规则与客户理解不一致"],
        "account": ["账号状态异常或凭证失效", "会员权益说明不充分"],
        "other": ["客户诉求未一次性准确识别", "跨部门协同处理链路较长"],
    }
    causes = list(mapping.get(category, mapping["other"]))
    if "多次" in text or "一直" in text:
        causes.append("问题被多次转交但未闭环")
    return causes


# 生成投诉分析摘要文本
def _summary(category: str, sentiment: str, severity: str, root_causes: list[str]) -> str:
    sentiment_text = {
        "angry": "客户情绪非常激动",
        "negative": "客户明显不满",
        "neutral": "客户情绪中性",
        "positive": "客户情绪平稳",
    }.get(sentiment, "客户情绪中性")
    return (
        f"客户投诉类别为{category}，{sentiment_text}，严重程度 {severity}。"
        f"主要根因：{root_causes[0] if root_causes else '待进一步核实'}。"
        "建议先安抚客户情绪，再按处理建议逐项推进并同步进度。"
    )
