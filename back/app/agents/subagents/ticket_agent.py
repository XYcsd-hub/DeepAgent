"""投诉与工单子 Agent：投诉分析、处理方案生成、工单创建与流转。

负责处理客户投诉分析、生成处理方案，以及已有工单的查询、更新、分配和关闭。

核心功能：
1. 定义 TicketAgent（name=ticket）的关键词与可用工具集合。
2. handle：根据是否提供工单号，分别走已有工单处理或新投诉处理流程。
3. _handle_ticket：对已有工单执行关闭、分配、更新状态或查询。
4. _handle_complaint：对新投诉先分析原因，必要时创建工单并生成处理方案。
5. _ticket_title / _summary / _next_action：生成工单标题、中文摘要与下一步建议。

核心流程：
1. 请求分流（TicketAgent.handle）
区分已有工单与新投诉
从原话或上下文提取工单号，存在工单号时走 _handle_ticket，否则走 _handle_complaint。

2. 已有工单流转（_handle_ticket）
处理工单操作
按客户意图依次匹配关闭工单、分配处理人、开始处理或默认查询，并调用对应工单工具。

3. 新投诉处理（_handle_complaint / _ticket_title）
分析、建单与方案
先调用 analyze_complaint 分析类别与严重程度，按严重程度映射优先级并调用 create_ticket，同时调用 generate_solution 生成处理方案。

4. 结果汇总（_summary / _next_action）
生成工单摘要与建议
汇总投诉分析、处理方案、工单创建/更新/分配/关闭结果与失败信息，并给出下一步动作建议。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.agents.subagents import BaseSubAgent

logger = logging.getLogger(__name__)

# 投诉意图关键词
_COMPLAINT_WORDS = ("投诉", "差评", "不满", "生气", "愤怒", "态度", "举报", "维权", "赔偿", "曝光")
# 工单意图关键词
_TICKET_WORDS = ("工单", "建单", "登记", "跟进", "处理", "反馈", "解决")


# 投诉与工单业务子 Agent
class TicketAgent(BaseSubAgent):
    """投诉与工单业务子 Agent。"""

    # 子 Agent 名称
    name = "ticket"
    # 能力描述
    description = "分析投诉原因、生成处理方案、创建/更新/分配/关闭工单"
    # 业务域关键词
    keywords = [
        "投诉", "差评", "工单", "不满", "生气", "愤怒", "态度", "举报", "维权",
        "12315", "消协", "曝光", "赔偿", "道歉", "建单", "登记", "跟进", "处理",
        "解决", "反馈", "客服态度", "工单进度", "我的工单",
    ]
    # 可调用工具列表
    tools = [
        "analyze_complaint",
        "generate_solution",
        "create_ticket",
        "update_ticket",
        "assign_ticket",
        "close_ticket",
    ]

    # 处理投诉或工单请求（按是否已有工单号分流）
    async def handle(self, query: str, context: dict[str, Any]) -> dict[str, Any]:
        """处理投诉或工单请求，返回契约结构。"""
        ticket_no = self.ticket_no(query, context)
        # 带工单号走已有工单流转，否则按新投诉处理
        if ticket_no:
            results = self._handle_ticket(query, context, ticket_no)
        else:
            results = self._handle_complaint(query, context)
        summary = self._summary(query, results)
        data = self.merged_data(results)
        data["next_action"] = self._next_action(results)
        return self.build_response(summary, results, data)

    # ------------------------------------------------------------------ 工单
    # 已有工单：查询、更新状态、分配或关闭
    def _handle_ticket(
        self, query: str, context: dict[str, Any], ticket_no: str
    ) -> list[dict[str, Any]]:
        """已有工单：查询、更新状态、分配或关闭。"""
        # 客户要求关闭或结案时调用关闭工具
        if self.wants(query, "关闭", "已解决", "结案", "完成"):
            return self.run_tools(
                [
                    (
                        "close_ticket",
                        {
                            "ticket_no": ticket_no,
                            "resolution": (query or "客户问题已解决")[:200],
                        },
                    )
                ],
                context,
                limit=1,
            )
        # 客户要求分配时解析处理人编号，有编号则分配，否则标记为已分配
        if self.wants(query, "分配", "指派", "转给"):
            match = re.search(r"客服\s*(\d+)|处理人\s*(\d+)|用户\s*(\d+)", query or "")
            assignee = None
            if match:
                assignee = next((item for item in match.groups() if item), None)
            arguments: dict[str, Any] = {"ticket_no": ticket_no, "note": (query or "")[:200]}
            if assignee:
                arguments["assignee_id"] = int(assignee)
            if "assignee_id" in arguments:
                return self.run_tools(
                    [("assign_ticket", arguments)], context, limit=1
                )
            return self.run_tools(
                [("update_ticket", {"ticket_no": ticket_no, "status": "assigned", "note": (query or "")[:200]})],
                context,
                limit=1,
            )
        # 客户要求开始处理时把状态更新为处理中
        if self.wants(query, "开始处理", "处理中", "跟进"):
            return self.run_tools(
                [
                    (
                        "update_ticket",
                        {
                            "ticket_no": ticket_no,
                            "status": "in_progress",
                            "note": (query or "")[:200],
                        },
                    )
                ],
                context,
                limit=1,
            )
        # 默认仅查询工单信息
        return self.run_tools([("update_ticket", {"ticket_no": ticket_no})], context, limit=1)

    # ------------------------------------------------------------------ 投诉
    # 新投诉：分析 → 建单 → 生成方案（最多 3 个工具）
    def _handle_complaint(
        self, query: str, context: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """新投诉：分析 → 建单 → 生成方案（最多 3 个工具）。"""
        # 先分析投诉原因、类别与严重程度
        results = self.run_tools(
            [("analyze_complaint", {"content": query})], context, limit=1
        )
        analysis = self.first_data(results, "analyze_complaint")
        category = str(analysis.get("category") or "other")
        severity = str(analysis.get("severity") or "normal")

        follow_calls: list[tuple[str, dict[str, Any]]] = []
        # 含投诉或工单相关关键词时创建工单，优先级跟随严重程度
        if self.wants(query, *_TICKET_WORDS) or self.wants(query, *_COMPLAINT_WORDS):
            priority = {
                "urgent": "urgent",
                "high": "high",
                "normal": "normal",
                "low": "low",
            }.get(severity, "normal")
            follow_calls.append(
                (
                    "create_ticket",
                    {
                        "title": self._ticket_title(query, category),
                        "description": (query or "")[:1000],
                        "customer_id": self.customer_id(context),
                        "order_no": self.order_no(query, context),
                        "category": category,
                        "priority": priority,
                        "source": "chat",
                        "tags": ["客户投诉", analysis.get("category_label", "其他")],
                    },
                )
            )
        # 根据分析结果生成处理方案
        follow_calls.append(
            (
                "generate_solution",
                {
                    "category": category,
                    "severity": severity,
                    "customer_id": self.customer_id(context),
                },
            )
        )
        results += self.run_tools(follow_calls, context, limit=2)
        return results

    # 生成工单标题
    @staticmethod
    def _ticket_title(query: str, category: str) -> str:
        """生成工单标题。"""
        # 类别到中文标题前缀的映射
        labels = {
            "logistics": "物流投诉",
            "refund": "退款投诉",
            "quality": "商品质量投诉",
            "service": "服务态度投诉",
            "invoice": "发票问题",
            "price": "价格问题",
            "account": "账号会员问题",
            "other": "客户投诉",
        }
        label = labels.get(category, "客户投诉")
        text = (query or "").strip().replace("\n", " ")
        return f"{label}：{text[:40] or '客户反馈问题'}"

    # ------------------------------------------------------------------ 汇总
    # 汇总投诉分析、工单与处理方案结果
    def _summary(self, query: str, results: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        # 展示投诉分析结论
        analysis = self.first_data(results, "analyze_complaint")
        if analysis:
            parts.append(
                f"已分析投诉：类别为{analysis.get('category_label')}，"
                f"客户情绪 {analysis.get('sentiment')}，严重程度 {analysis.get('severity')}。"
            )
            causes = analysis.get("root_causes") or []
            if causes:
                parts.append(f"主要根因：{causes[0]}。")
        # 展示处理方案与补偿选项
        solution = self.first_data(results, "generate_solution")
        if solution:
            steps = solution.get("steps") or []
            if steps:
                parts.append("处理方案：" + "；".join(steps[:3]) + "。")
            compensation = solution.get("compensation_options") or []
            if compensation:
                parts.append("补偿选项：" + "、".join(compensation[:2]) + "。")
        # 展示工单创建结果
        created = self.first_data(results, "create_ticket")
        if created:
            if created.get("created"):
                parts.append(
                    f"已创建工单 {created.get('ticket_no')}（优先级 "
                    f"{created.get('priority')}），承诺{created.get('sla_text', '24 小时内响应')}。"
                )
            elif created.get("message"):
                parts.append(str(created["message"]))
        # 展示工单状态更新结果
        updated = self.first_data(results, "update_ticket")
        if updated:
            parts.append(
                f"工单 {updated.get('ticket_no')} 当前状态为"
                f"{self.status_label(updated.get('status'))}。"
            )
        # 展示工单关闭结果
        closed = self.first_data(results, "close_ticket")
        if closed:
            if closed.get("closed"):
                parts.append(f"工单 {closed.get('ticket_no')} 已关闭（方案：{closed.get('resolution')}）。")
            elif closed.get("message"):
                parts.append(str(closed["message"]))
        # 展示工单分配结果
        assigned = self.first_data(results, "assign_ticket")
        if assigned:
            if assigned.get("assigned"):
                parts.append(
                    f"工单已分配给 {assigned.get('assignee_name') or assigned.get('assignee_id')}。"
                )
            elif assigned.get("message"):
                parts.append(str(assigned["message"]))
        # 汇总失败信息
        errors = self.errors_text(results)
        if errors:
            parts.append(f"部分操作失败（{errors}），建议转人工跟进。")
        return "".join(parts) or "已收到您的反馈，正在为您登记处理。"

    # 根据执行结果给出下一步动作建议
    def _next_action(self, results: list[dict[str, Any]]) -> str:
        if self.first_data(results, "close_ticket").get("closed"):
            return "工单已关闭，可回访确认满意度。"
        if self.first_data(results, "create_ticket").get("created"):
            return "工单已创建，告知客户处理时效并同步进展。"
        if self.first_data(results, "update_ticket"):
            return "告知客户当前处理进度。"
        return "如客户需要建单跟进，请确认问题描述与优先级。"
