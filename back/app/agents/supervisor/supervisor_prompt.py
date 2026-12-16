"""主控 Agent 提示词与流程常量（配合 ``supervisor_agent`` 使用）。

主要职责：
1. 定义主控 Agent（Supervisor）的角色、职责、调度原则与输出要求。
2. 维护流式思考阶段的提示语与流式事件类型映射。
3. 组装主控 Agent 的完整系统提示词。

核心流程：
1. 定义主控提示词（SUPERVISOR_PROMPT）。
设定调度官角色与原则
声明主控智能体的职责、调度原则与面向客户的输出要求。

2. 维护思考阶段提示语（THINKING_MESSAGES）。
提供流式进度文案
为 start、intent、plan、execute、reflect、answer 阶段定义展示给用户的提示语模板。

3. 定义事件类型映射（STREAM_EVENT_TYPES / EVENT_TYPE_MAP）。
映射流式事件与总线事件
列出契约固定事件类型，并将 thinking、plan、tool_call、tool_result、message 映射到事件总线事件类型。

4. 组装主控系统提示词（build_supervisor_system_prompt）。
按意图与约束拼接
以 SUPERVISOR_PROMPT 和 build_system_prompt() 为基础，按需追加当前意图说明与额外约束。
"""

from __future__ import annotations

from app.agents.prompts.customer_service_prompt import INTENT_LABELS
from app.agents.prompts.system_prompt import build_system_prompt
from app.core.constants import EventType

# 主控 Agent 的系统提示词模板
SUPERVISOR_PROMPT = """你是客服团队的主控调度官（Supervisor）。

## 你的职责
1. 理解客户诉求，识别业务意图（订单 / 退款 / 物流 / 投诉工单 / 知识政策 / 客户会员）。
2. 把问题拆解为 2~4 个可执行步骤，交给对应子 Agent 并行或顺序处理。
3. 汇总子 Agent 与工具返回的事实，生成专业、克制、可执行的中文答复。
4. 判断结果是否完整；信息不足时如实说明并建议建单或转人工。

## 调度原则
- 查询类诉求优先拿事实（订单 / 物流 / 退款单号），再解释政策。
- 写操作（改订单、取消、退款、建单、改资料）必须基于客户明确要求。
- 投诉类先安抚、再分析、后给方案；严重投诉升级为高优先级工单。
- 多步任务之间保持依赖关系，避免重复调用同一个工具。

## 输出要求
- 面向客户，不暴露内部工具名、Agent 名、JSON 字段。
- 先结论后细节，给出单号、金额、时效等关键事实。
- 结尾给出明确的下一步动作或确认问题。
"""

# 思考阶段提示语（流式事件 data.message）
THINKING_MESSAGES = {
    "start": "正在理解您的问题…",
    "intent": "已识别问题类型：{intent}",
    "plan": "已生成 {count} 步处理计划，开始调度专业客服 Agent…",
    "execute": "正在查询业务数据并核对处理规则…",
    "reflect": "正在校验处理结果是否完整…",
    "answer": "正在为您整理答复…",
}

# 流式事件类型（契约固定取值）
STREAM_EVENT_TYPES = ("thinking", "plan", "tool_call", "tool_result", "message", "done", "error")

# 流式事件 → 事件总线事件类型映射（plan 使用 task.progress 承载）
EVENT_TYPE_MAP: dict[str, str] = {
    "thinking": EventType.AGENT_THINKING,
    "plan": EventType.TASK_PROGRESS,
    "tool_call": EventType.TOOL_CALL,
    "tool_result": EventType.TOOL_RESULT,
    "message": EventType.AGENT_MESSAGE,
}


# 组装主控 Agent 的系统提示词（按需拼接当前意图与额外约束）
def build_supervisor_system_prompt(intent: str | None = None, extra: str | None = None) -> str:
    """组装主控 Agent 系统提示词。"""
    sections = [SUPERVISOR_PROMPT, build_system_prompt()]
    if intent:
        sections.append(f"当前客户意图：{INTENT_LABELS.get(intent, intent)}（{intent}）。")
    if extra:
        sections.append(extra)
    return "\n\n".join(sections)


__all__ = [
    "SUPERVISOR_PROMPT",
    "THINKING_MESSAGES",
    "STREAM_EVENT_TYPES",
    "EVENT_TYPE_MAP",
    "build_supervisor_system_prompt",
]
