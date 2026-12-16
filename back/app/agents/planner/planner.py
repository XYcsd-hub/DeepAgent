"""
任务规划器：关键词规则 + LLM 兜底，把客户诉求拆解为 2~4 个可执行步骤。

核心流程：
1. 意图识别（detect_intent）
识别用户需求
根据关键词、强意图规则和关键词得分，判断用户属于哪种业务场景。
例如：订单查询、退款、物流、投诉、会员、政策咨询。

2. 规则规划（rule_plan）
生成预设计划
根据识别出的业务意图，调用对应的规则计划构造方法。
例如：退款请求进入 _refund_plan()，物流请求进入 _logistics_plan()。

3. LLM 规划（plan / _from_llm）
模型增强
将用户请求、上下文和 Agent 能力清单交给大模型，让模型生成任务计划，再校验 Agent、工具和步骤是否合法。
模型规划失败或结果不合法时，回退到规则计划。

4. 技能匹配（skill_manager.match）
匹配专业技能
根据用户诉求和意图，从技能库中匹配相关 Skill，并将匹配结果写入上下文，供后续回答阶段使用。

5. 计划数据组织（Plan / PlanStep）
统一计划结构
将规划结果转换为统一的数据结构，记录任务步骤、执行 Agent、工具、操作类型和依赖关系，交给 Executor。
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from app.agents.planner.plan_schema import Plan, PlanStep
from app.agents.prompts.task_prompt import build_plan_prompt
from app.core.config import settings
from app.llm.llm_manager import llm_manager

logger = logging.getLogger(__name__)

# 意图关键词（越靠前优先级越高，用于打分并列时的裁决）
INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "complaint_ticket": (
        "投诉", "差评", "工单", "不满", "生气", "愤怒", "态度", "举报", "维权",
        "12315", "消协", "曝光", "赔偿", "道歉",
    ),
    "logistics": (
        "物流", "快递", "运单", "到哪", "派送", "签收", "包裹", "顺丰", "圆通",
        "中通", "韵达", "京东物流", "滞留", "丢件", "破损", "发货", "配送",
    ),
    "payment_refund": (
        "退款", "退钱", "退一下", "退我", "申请退", "仅退款", "打款", "到账",
        "退款单", "退款进度", "售后", "退货", "退回",
    ),
    "order_inquiry": (
        "订单", "单号", "查单", "改地址", "收货地址", "改电话", "改收货",
        "取消订单", "不要了", "买的东西", "我的单", "订单状态",
    ),
    "account": (
        "会员", "积分", "等级", "权益", "客户资料", "手机号", "邮箱", "改名",
        "账户", "账号", "注销", "绑定",
    ),
    "knowledge": (
        "政策", "规则", "怎么退", "能不能退", "时效", "多久", "流程", "规定",
        "发票", "常见问题", "如何", "怎么办", "可以吗",
    ),
}

_PRIORITY = list(INTENT_KEYWORDS.keys())

# 强意图规则：按业务优先级排列，命中即返回（避免“我的订单到哪了”被判成订单查询）
_STRONG_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "complaint_ticket",
        ("投诉", "差评", "举报", "维权", "12315", "消协", "曝光", "赔偿", "道歉", "工单"),
    ),
    (
        "payment_refund",
        ("退款", "退钱", "退货", "售后", "到账", "退款单", "退款进度", "仅退款"),
    ),
    (
        "logistics",
        (
            "物流", "快递", "运单", "到哪", "派送", "签收", "包裹", "配送",
            "发货了吗", "滞留", "丢件", "催件",
        ),
    ),
    (
        "order_inquiry",
        ("订单", "单号", "改地址", "修改地址", "取消订单", "不要了", "不想要"),
    ),
    ("account", ("会员", "积分", "等级", "权益", "客户资料", "账户", "账号")),
    ("knowledge", ("政策", "规则", "规定", "流程", "发票", "常见问题", "时效")),
)

_INTENT_LABELS = {
    "order_inquiry": "订单查询与修改",
    "payment_refund": "支付与退款",
    "logistics": "物流查询与异常",
    "complaint_ticket": "投诉与工单",
    "knowledge": "政策与常见问题",
    "account": "客户资料与会员",
    "general": "综合咨询",
}

# 政策咨询词 / 个人办理动作词：用于区分“问规则”与“办业务”
_POLICY_QUERY_WORDS = (
    "规则", "政策", "规定", "流程", "标准", "条款", "是什么", "什么意思",
    "多少天", "几天", "多久", "怎么退", "能不能退", "可以退吗", "怎么处理",
)
_PERSONAL_ACTION_WORDS = (
    "我的订单", "我的单", "申请退款", "帮我退", "我要退", "帮我查", "查询我的",
    "退款进度", "退款单", "订单号", "物流到哪", "我的工单",
)

_CANCEL_WORDS = ("取消", "不要了", "不想要", "退单")
_MODIFY_WORDS = ("改地址", "修改地址", "换地址", "改电话", "改收货", "修改收货", "改一下地址")
_APPLY_REFUND_WORDS = ("申请退款", "帮我退", "我要退", "要退款", "退一下", "提交退款", "办理退款")
_ABNORMAL_WORDS = ("异常", "滞留", "丢件", "破损", "不更新", "没更新", "三天", "两天", "催", "太久", "一直不动")
_COMPLAIN_WORDS = ("投诉", "差评", "赔偿", "太慢", "不满", "生气", "没人管", "曝光")
_MODIFY_ACCOUNT_WORDS = ("修改资料", "更新资料", "改手机号", "换手机号", "改邮箱", "修改邮箱", "改名字")

_ORDER_NO_RE = re.compile(r"\b(SO\d{8,}|ORD\d{6,})\b", re.IGNORECASE)
_TICKET_NO_RE = re.compile(r"\b(TK\d{8,})\b", re.IGNORECASE)
_REFUND_NO_RE = re.compile(r"\b(RF\d{8,})\b", re.IGNORECASE)


# 任务规划器：按规则或 LLM 将客户诉求拆解为可执行步骤
class Planner:
    """任务规划器。"""

    # ------------------------------------------------------------------ 初始化
    # 初始化规划器，use_llm 控制是否启用 LLM 规划
    def __init__(self, use_llm: bool = True) -> None:
        self.use_llm = use_llm

    # ------------------------------------------------------------------ 意图
    # 识别客户意图：政策咨询优先，其次强业务规则，最后关键词打分兜底
    def detect_intent(self, query: str) -> str:
        """识别意图：政策咨询优先，其次强业务规则，最后关键词打分兜底。"""
        text = query or ""
        # 纯政策咨询（无具体订单/退款单，无个人办理动作）→ knowledge
        if (
            any(word in text for word in _POLICY_QUERY_WORDS)
            and not _ORDER_NO_RE.search(text)
            and not _REFUND_NO_RE.search(text)
            and not any(word in text for word in _PERSONAL_ACTION_WORDS)
        ):
            return "knowledge"
        for intent, words in _STRONG_RULES:
            if any(word in text for word in words):
                return intent
        scores: dict[str, int] = {}
        for intent, keywords in INTENT_KEYWORDS.items():
            score = sum(len(word) for word in keywords if word in text)
            if score:
                scores[intent] = score
        if not scores:
            return "general"
        # 得分并列时按 _PRIORITY 中的先后顺序裁决（索引越小优先级越高）
        return max(scores, key=lambda intent: (scores[intent], -_PRIORITY.index(intent)))

    # 获取意图对应的中文标签
    def intent_label(self, intent: str) -> str:
        """意图中文标签。"""
        return _INTENT_LABELS.get(intent, intent)

    # 判断文本是否命中任一关键词
    @staticmethod
    def _match(query: str, words: tuple[str, ...]) -> bool:
        return any(word in query for word in words)

    # ------------------------------------------------------------------ 规则计划
    # 基于关键词规则生成执行计划（工单号/退款单号命中时走专门的查询流程）
    def rule_plan(self, query: str, context: dict[str, Any] | None = None) -> Plan:
        """基于关键词规则生成计划。"""
        context = context or {}
        intent = str(context.get("intent") or self.detect_intent(query))
        # 已提供工单号 / 退款单号时走专门的查询流程
        ticket_match = _TICKET_NO_RE.search(query or "")
        refund_match = _REFUND_NO_RE.search(query or "")
        if ticket_match:
            intent = "complaint_ticket"
            steps = self._ticket_query_plan(query, context)
        elif refund_match:
            intent = "payment_refund"
            steps = self._refund_query_plan(query, context)
        else:
            # 按识别出的意图选择对应的规则计划构造器，未匹配时使用综合兜底计划
            builder = {
                "order_inquiry": self._order_plan,
                "payment_refund": self._refund_plan,
                "logistics": self._logistics_plan,
                "complaint_ticket": self._complaint_plan,
                "knowledge": self._knowledge_plan,
                "account": self._account_plan,
            }.get(intent, self._general_plan)
            steps = builder(query, context)
        # 兜底：保证至少 2 步、最多 4 步
        if len(steps) < 2:
            steps.append(
                PlanStep(
                    step=len(steps) + 1,
                    title="检索客服相关政策",
                    agent="knowledge",
                    action="read",
                    tools=["search_customer_policy"],
                    depends_on=[len(steps)] if steps else [],
                )
            )
        plan = Plan(
            intent=intent,
            summary=f"{_INTENT_LABELS.get(intent, intent)}：共 {min(len(steps), 4)} 个执行步骤",
            steps=steps[:4],
            rationale="按关键词规则匹配业务处理流程",
            source="rule",
        )
        return plan

    # -- 各意图规则 ---------------------------------------------------------
    # 订单查询/修改/取消的规则计划
    def _order_plan(self, query: str, context: dict[str, Any]) -> list[PlanStep]:
        steps = [
            PlanStep(
                step=1,
                title="查询订单详情与当前状态",
                agent="order",
                action="read",
                tools=["get_order"],
            )
        ]
        if self._match(query, _CANCEL_WORDS):
            steps.append(
                PlanStep(
                    step=2,
                    title="取消未发货订单并确认退款安排",
                    agent="order",
                    action="write",
                    tools=["cancel_order"],
                    depends_on=[1],
                )
            )
        elif self._match(query, _MODIFY_WORDS):
            steps.append(
                PlanStep(
                    step=2,
                    title="修改订单收货信息",
                    agent="order",
                    action="write",
                    tools=["modify_order"],
                    depends_on=[1],
                )
            )
        else:
            steps.append(
                PlanStep(
                    step=2,
                    title="核对物流与履约状态",
                    agent="logistics",
                    action="read",
                    tools=["get_tracking_info"],
                    depends_on=[1],
                )
            )
        steps.append(
            PlanStep(
                step=3,
                title="检索订单与售后政策",
                agent="knowledge",
                action="read",
                tools=["search_customer_policy"],
                depends_on=[2],
            )
        )
        return steps

    # 退款资格判断、退款申请与进度查询的规则计划
    def _refund_plan(self, query: str, context: dict[str, Any]) -> list[PlanStep]:
        steps = [
            PlanStep(
                step=1,
                title="核实订单状态与实付金额",
                agent="order",
                action="read",
                tools=["get_order"],
            ),
            PlanStep(
                step=2,
                title="判断退款资格与可退金额",
                agent="payment",
                action="read",
                tools=["check_refund_eligibility"],
                depends_on=[1],
            ),
        ]
        if self._match(query, _APPLY_REFUND_WORDS) or self._match(query, ("退款", "退货")):
            steps.append(
                PlanStep(
                    step=3,
                    title="创建退款申请（符合条件时）",
                    agent="payment",
                    action="write",
                    tools=["create_refund"],
                    depends_on=[2],
                )
            )
        else:
            steps.append(
                PlanStep(
                    step=3,
                    title="查询退款进度",
                    agent="payment",
                    action="read",
                    tools=["query_refund"],
                    depends_on=[2],
                )
            )
        steps.append(
            PlanStep(
                step=4,
                title="检索退款到账政策",
                agent="knowledge",
                action="read",
                tools=["search_customer_policy"],
                depends_on=[3],
            )
        )
        return steps

    # 物流查询、异常上报与投诉跟进的规则计划
    def _logistics_plan(self, query: str, context: dict[str, Any]) -> list[PlanStep]:
        steps = [
            PlanStep(
                step=1,
                title="查询物流轨迹与异常判断",
                agent="logistics",
                action="read",
                tools=["get_tracking_info"],
            )
        ]
        if self._match(query, _ABNORMAL_WORDS):
            steps.append(
                PlanStep(
                    step=2,
                    title="上报物流异常并登记处理",
                    agent="logistics",
                    action="write",
                    tools=["report_logistics_issue"],
                    depends_on=[1],
                )
            )
        if self._match(query, _COMPLAIN_WORDS):
            steps.append(
                PlanStep(
                    step=len(steps) + 1,
                    title="创建工单跟进物流问题",
                    agent="ticket",
                    action="write",
                    tools=["create_ticket"],
                    depends_on=[len(steps)],
                )
            )
        steps.append(
            PlanStep(
                step=len(steps) + 1,
                title="检索物流异常赔付政策",
                agent="knowledge",
                action="read",
                tools=["search_customer_policy"],
                depends_on=[len(steps)],
            )
        )
        return steps

    # 投诉分析、处理方案生成与工单创建的规则计划
    def _complaint_plan(self, query: str, context: dict[str, Any]) -> list[PlanStep]:
        return [
            PlanStep(
                step=1,
                title="分析投诉原因与严重程度",
                agent="ticket",
                action="analyze",
                tools=["analyze_complaint"],
            ),
            PlanStep(
                step=2,
                title="生成投诉处理方案",
                agent="ticket",
                action="analyze",
                tools=["generate_solution"],
                depends_on=[1],
            ),
            PlanStep(
                step=3,
                title="创建工单并安排跟进",
                agent="ticket",
                action="write",
                tools=["create_ticket"],
                depends_on=[2],
            ),
            PlanStep(
                step=4,
                title="检索补偿与售后政策",
                agent="knowledge",
                action="read",
                tools=["search_customer_policy"],
                depends_on=[3],
            ),
        ]

    # 政策与常见问题检索的规则计划
    def _knowledge_plan(self, query: str, context: dict[str, Any]) -> list[PlanStep]:
        return [
            PlanStep(
                step=1,
                title="检索客服政策",
                agent="knowledge",
                action="read",
                tools=["search_customer_policy"],
            ),
            PlanStep(
                step=2,
                title="检索常见问题解答",
                agent="knowledge",
                action="read",
                tools=["search_faq"],
                depends_on=[1],
            ),
        ]

    # 客户资料与会员信息查询/更新的规则计划
    def _account_plan(self, query: str, context: dict[str, Any]) -> list[PlanStep]:
        steps = [
            PlanStep(
                step=1,
                title="查询客户资料与标签",
                agent="account",
                action="read",
                tools=["get_customer_info"],
            ),
            PlanStep(
                step=2,
                title="查询会员等级与权益",
                agent="account",
                action="read",
                tools=["get_membership"],
                depends_on=[1],
            ),
        ]
        if self._match(query, _MODIFY_ACCOUNT_WORDS):
            steps.append(
                PlanStep(
                    step=3,
                    title="更新客户联系方式/资料",
                    agent="account",
                    action="write",
                    tools=["update_customer_info"],
                    depends_on=[2],
                )
            )
        return steps

    # 综合咨询的兜底规则计划（复用知识检索流程）
    def _general_plan(self, query: str, context: dict[str, Any]) -> list[PlanStep]:
        return self._knowledge_plan(query, context)

    # 已知工单号时的查询与流转规则计划
    def _ticket_query_plan(self, query: str, context: dict[str, Any]) -> list[PlanStep]:
        """已知工单号：查询工单，并按需分配/更新/关闭。"""
        steps = [
            PlanStep(
                step=1,
                title="查询工单当前状态与处理人",
                agent="ticket",
                action="read",
                tools=["update_ticket"],
            )
        ]
        if self._match(query, ("关闭", "结案", "已解决")):
            steps.append(
                PlanStep(
                    step=2,
                    title="关闭工单并记录解决方案",
                    agent="ticket",
                    action="write",
                    tools=["close_ticket"],
                    depends_on=[1],
                )
            )
        elif self._match(query, ("分配", "指派", "转给")):
            steps.append(
                PlanStep(
                    step=2,
                    title="分配工单处理人",
                    agent="ticket",
                    action="write",
                    tools=["assign_ticket"],
                    depends_on=[1],
                )
            )
        elif self._match(query, ("开始处理", "处理中", "跟进", "更新")):
            steps.append(
                PlanStep(
                    step=2,
                    title="更新工单处理状态",
                    agent="ticket",
                    action="write",
                    tools=["update_ticket"],
                    depends_on=[1],
                )
            )
        else:
            steps.append(
                PlanStep(
                    step=2,
                    title="检索工单处理时效政策",
                    agent="knowledge",
                    action="read",
                    tools=["search_customer_policy"],
                    depends_on=[1],
                )
            )
        return steps

    # 已知退款单号时的退款进度查询规则计划
    def _refund_query_plan(self, query: str, context: dict[str, Any]) -> list[PlanStep]:
        """已知退款单号：直接查询退款进度。"""
        return [
            PlanStep(
                step=1,
                title="查询退款单进度与到账状态",
                agent="payment",
                action="read",
                tools=["query_refund"],
            ),
            PlanStep(
                step=2,
                title="检索退款到账时效政策",
                agent="knowledge",
                action="read",
                tools=["search_customer_policy"],
                depends_on=[1],
            ),
        ]

    # ------------------------------------------------------------------ LLM 计划
    # 生成执行计划：优先规则计划，开启 LLM 且非 mock 模式时尝试模型增强
    async def plan(
        self,
        query: str,
        context: dict[str, Any] | None = None,
        *,
        use_llm: bool | None = None,
    ) -> Plan:
        """生成计划：规则优先，LLM 兜底/增强。"""
        caller_context = context if isinstance(context, dict) else {}
        context = dict(context or {})
        intent = str(context.get("intent") or self.detect_intent(query))
        context["intent"] = intent
        try:
            from app.harness.skill_manager.skill_manager import skill_manager

            # 匹配技能库中的技能，并按当前 Agent 配置过滤可用技能
            matches = skill_manager.match(query, intent=intent, top_k=3)
            allowed_skills = (
                (context.get("agent_config") or {}).get("skills") or []
            )
            if allowed_skills:
                allowed_set = {str(item) for item in allowed_skills}
                matches = [
                    item
                    for item in matches
                    if str(item.get("name")) in allowed_set
                ]
            context["skill"] = matches[0] if matches else None
            context["skill_matches"] = [item.get("name") for item in matches]
        except Exception as exc:  # pragma: no cover - 技能可选
            logger.debug("技能匹配失败: %s", exc)
            context["skill"] = None
        # 调用方（Supervisor）需要在后续回答阶段读取技能正文
        caller_context["skill"] = context.get("skill")
        caller_context["skill_matches"] = context.get("skill_matches") or []
        fallback = self.rule_plan(query, context)
        use_llm = self.use_llm if use_llm is None else use_llm
        # 未启用 LLM 或处于 mock 模式时，直接使用规则计划
        if not use_llm or str(getattr(settings, "llm_provider", "mock")) == "mock":
            return fallback
        try:
            agents = self._agent_specs()
            prompt = build_plan_prompt(query, context, agents)
            # 在线程池中调用同步的 LLM 接口，避免阻塞事件循环
            payload = await asyncio.to_thread(
                llm_manager.chat_json,
                [
                    {"role": "system", "content": "你是严谨的任务规划器，只输出 JSON。"},
                    {"role": "user", "content": prompt},
                ],
            )
            plan = self._from_llm(payload, intent, fallback)
            if plan is not None:
                return plan
        except Exception as exc:  # pragma: no cover - 远程依赖
            logger.warning("LLM 规划失败，使用规则计划: %s", exc)
        return fallback

    # 解析并校验 LLM 返回的计划 JSON，非法时返回 None 由规则计划兜底
    def _from_llm(
        self, payload: dict[str, Any], intent: str, fallback: Plan
    ) -> Plan | None:
        """校验 LLM 返回的计划，非法时返回 None。"""
        if not isinstance(payload, dict):
            return None
        raw_steps = payload.get("steps")
        if not isinstance(raw_steps, list) or not 2 <= len(raw_steps) <= 4:
            return None
        agent_specs = {spec["name"]: spec for spec in self._agent_specs()}
        steps: list[PlanStep] = []
        for index, item in enumerate(raw_steps, start=1):
            if not isinstance(item, dict):
                return None
            agent_name = str(item.get("agent") or "")
            spec = agent_specs.get(agent_name)
            if spec is None:
                return None
            # 只保留该子 Agent 声明支持的工具，未指定时默认使用其第一个工具
            tools = [str(tool) for tool in (item.get("tools") or []) if str(tool) in spec["tools"]]
            if not tools:
                tools = list(spec["tools"][:1])
            # 未显式声明依赖时，默认依赖上一步（第一步无依赖）
            default_depends = [index - 1] if index > 1 else []
            raw_depends = item.get("depends_on") or default_depends
            steps.append(
                PlanStep(
                    step=index,
                    title=str(item.get("title") or f"步骤{index}"),
                    agent=agent_name,
                    action=str(item.get("action") or "read"),
                    tools=tools,
                    depends_on=[int(dep) for dep in raw_depends if str(dep).isdigit()],
                )
            )
        llm_intent = str(payload.get("intent") or intent)
        if llm_intent not in INTENT_KEYWORDS and llm_intent != "general":
            llm_intent = intent
        return Plan(
            intent=llm_intent,
            summary=str(payload.get("summary") or fallback.summary),
            steps=steps,
            rationale="LLM 规划",
            source="llm",
        )

    # 读取已注册子 Agent 的能力清单（延迟导入，避免模块间循环依赖）
    @staticmethod
    def _agent_specs() -> list[dict[str, Any]]:
        """读取已注册子 Agent 的能力清单（延迟导入避免循环）。"""
        try:
            from app.agents.subagents import list_subagents

            return list_subagents()
        except Exception as exc:  # pragma: no cover
            logger.warning("读取子 Agent 清单失败: %s", exc)
            return []


# 全局默认规划器单例
planner = Planner()

__all__ = ["Planner", "planner", "INTENT_KEYWORDS"]
