"""工具：生成投诉处理方案（只读）。

根据投诉类别、严重程度和会员等级，生成可执行的处理步骤、补偿建议与回复话术，
保证客服 Agent 在无 LLM 时也能给出专业方案。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Complaint, CustomerMembership
from app.harness.tool_manager.tool_schema import tool
from app.tools import demo_data

logger = logging.getLogger(__name__)

_SOLUTIONS: dict[str, dict[str, Any]] = {
    "logistics": {
        "steps": [
            "1. 安抚客户并致歉，说明已加急核实",
            "2. 联系承运商确认包裹位置与预计派送时间",
            "3. 4 小时内向客户同步核查结果",
            "4. 若超 48 小时无进展，按物流异常标准补偿或补发",
            "5. 工单闭环后 24 小时内回访",
        ],
        "compensation": ["订单实付金额 5%-10% 的补偿（最高 50 元）", "等值无门槛优惠券", "免运费权益一次"],
    },
    "refund": {
        "steps": [
            "1. 核实退款单当前状态与审核节点",
            "2. 若待审核则加急处理，并告知客户到账时效",
            "3. 若被驳回，说明具体原因并提供替代方案",
            "4. 超时未到账时登记支付渠道核查",
        ],
        "compensation": ["加急审核", "10-20 元无门槛券", "运费补偿"],
    },
    "quality": {
        "steps": [
            "1. 向客户致歉并请其提供商品问题照片/视频",
            "2. 确认问题后优先安排补发或换货",
            "3. 客户不接受换货时按实付金额退款",
            "4. 登记质量反馈至品控，避免同类问题",
        ],
        "compensation": ["免费补发/换货", "退货退款并承担运费", "20-50 元补偿券"],
    },
    "service": {
        "steps": [
            "1. 由资深客服致电/在线致歉",
            "2. 复盘首次响应与处理过程，明确责任人",
            "3. 安排专人跟进直至问题闭环",
            "4. 记录服务改进项并纳入质检",
        ],
        "compensation": ["服务补偿券", "会员积分补偿", "专属客服通道"],
    },
    "invoice": {
        "steps": [
            "1. 核实开票信息与订单金额",
            "2. 重新开具电子发票并发送至客户邮箱",
            "3. 说明发票查询与下载路径",
        ],
        "compensation": ["免费重开", "加急开票"],
    },
    "price": {
        "steps": [
            "1. 解释活动规则与优惠叠加方式",
            "2. 核实是否符合补差价条件",
            "3. 符合条件时补差价或发放等额优惠券",
        ],
        "compensation": ["补差价", "等额优惠券"],
    },
    "account": {
        "steps": [
            "1. 核实账号状态与实名信息",
            "2. 引导重置密码或解绑异常设备",
            "3. 会员权益异常时人工补发",
        ],
        "compensation": ["积分补发", "会员权益延期"],
    },
    "other": {
        "steps": [
            "1. 完整记录客户诉求并复述确认",
            "2. 24 小时内给出处理方案",
            "3. 转交对应责任部门并跟踪闭环",
        ],
        "compensation": ["根据实际损失协商补偿"],
    },
}


@tool(
    name="generate_solution",
    description=(
        "生成投诉/售后处理方案：处理步骤、补偿建议、回复话术和升级建议。"
        "可传投诉单号或直接传投诉类别与严重程度；用于给客户一个可执行的解决方案。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "complaint_no": {"type": "string", "description": "投诉单号"},
            "category": {
                "type": "string",
                "description": "投诉类别：logistics/refund/quality/service/invoice/price/account/other",
            },
            "severity": {
                "type": "string",
                "enum": ["low", "normal", "high", "urgent"],
                "description": "严重程度",
            },
            "customer_id": {"type": "integer", "description": "客户ID，用于匹配会员补偿标准"},
        },
        "additionalProperties": False,
    },
    permission="complaint:read",
    risk_level="low",
    tags=["complaint", "solution", "read"],
)
def generate_solution(
    complaint_no: str | None = None,
    category: str | None = None,
    severity: str = "normal",
    customer_id: int | None = None,
) -> dict[str, Any]:
    """生成投诉处理方案。"""
    record: dict[str, Any] | None = None
    member_level = "normal"
    if complaint_no:
        try:
            with session_scope() as session:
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
                    category = category or complaint.complaint_type
                    severity = severity or complaint.severity or "normal"
                    membership = session.execute(
                        select(CustomerMembership).where(
                            CustomerMembership.customer_id == complaint.customer_id
                        )
                    ).scalar_one_or_none()
                    if membership is not None:
                        member_level = membership.membership_level
        except Exception as exc:  # noqa: BLE001
            logger.warning("generate_solution 查询数据库失败，回退演示数据: %s", exc)
        if record is None:
            demo = demo_data.find_complaint(
                complaint_no=complaint_no, customer_id=customer_id
            )
            if demo is not None:
                record = demo_data.complaint_to_dict(demo_data.as_object(demo))
                category = category or demo.get("complaint_type") or demo.get("category")
                severity = severity or demo.get("severity") or "normal"

    category = category or "other"
    solution = _SOLUTIONS.get(category, _SOLUTIONS["other"])
    compensation = list(solution["compensation"])
    if member_level in {"gold", "platinum"}:
        compensation.append("按高等级会员标准上浮补偿（可申请 50 元以内补偿券）")
    if severity == "urgent":
        compensation.append("紧急工单：1 小时内响应，负责人直接跟进")

    reply = (
        f"非常抱歉给您带来不好的体验。针对您反馈的"
        f"{_category_label(category)}问题，我们已安排专人跟进："
        f"（1）{solution['steps'][1].split('. ', 1)[-1] if len(solution['steps']) > 1 else solution['steps'][0]}；"
        f"（2）处理结果会在 {('1 小时' if severity == 'urgent' else '4 小时' if severity == 'high' else '24 小时')}内同步给您；"
        f"（3）如造成损失，我们将按平台标准为您申请补偿。"
    )
    return {
        "generated": True,
        "complaint_no": complaint_no or (record or {}).get("complaint_no"),
        "complaint_type": category,
        "category_label": _category_label(category),
        "severity": severity,
        "member_level": member_level,
        "steps": solution["steps"],
        "compensation_options": compensation,
        "reply_template": reply,
        "escalate": severity in {"high", "urgent"},
        "escalate_to": "客服主管" if severity in {"high", "urgent"} else "一线客服",
        "follow_up": "方案执行后 24 小时内回访客户确认满意度",
        "source": (record or {}).get("source", "rule"),
    }


def _category_label(category: str) -> str:
    return {
        "logistics": "物流",
        "refund": "退款",
        "quality": "商品质量",
        "service": "服务",
        "invoice": "发票",
        "price": "价格",
        "account": "账号会员",
        "other": "售后",
    }.get(category, "售后")
