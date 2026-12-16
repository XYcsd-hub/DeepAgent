"""物流子 Agent：物流轨迹查询、异常识别与异常上报。

负责查询包裹物流轨迹，识别异常状态，并在客户反馈异常或轨迹异常时上报物流异常。

核心功能：
1. 定义 LogisticsAgent（name=logistics）的关键词与可用工具集合。
2. handle：查询物流轨迹，判断是否需要上报异常并调用异常上报工具。
3. _issue_type：根据客户描述识别异常类型（丢件/破损/地址错误/拒收/延误）。
4. _summary / _next_action：整理物流摘要与下一步建议。

核心流程：
1. 提取单号（LogisticsAgent.handle）
确定查询条件
从客户原话或上下文提取运单号、订单号与客户 ID，优先用运单号或订单号查询轨迹，否则按客户 ID 查询。

2. 查询物流轨迹（handle / run_tools）
调用轨迹工具
执行 get_tracking_info 获取包裹状态、最新位置、轨迹事件、异常分析与预计送达时间。

3. 异常识别与上报（_issue_type / handle）
按需登记物流异常
客户描述异常或系统判定 is_abnormal 且具备单号时，推断异常类型为丢件、破损、地址错误、拒收或延误并调用 report_logistics_issue。

4. 结果汇总（_summary / _next_action）
生成物流摘要与建议
整理轨迹、异常分析与上报结果为中文摘要，并根据上报或异常状态给出后续处理建议。
"""

from __future__ import annotations

import logging
from typing import Any

from app.agents.subagents import BaseSubAgent

logger = logging.getLogger(__name__)


# 物流业务子 Agent
class LogisticsAgent(BaseSubAgent):
    """物流业务子 Agent。"""

    # 子 Agent 名称
    name = "logistics"
    # 能力描述
    description = "查询物流轨迹与异常、上报物流异常、给出催件与赔付建议"
    # 业务域关键词
    keywords = [
        "物流", "快递", "运单", "到哪", "到哪了", "派送", "签收", "包裹", "配送",
        "顺丰", "圆通", "中通", "韵达", "京东物流", "ems", "发货了吗", "没收到",
        "滞留", "丢件", "破损", "延误", "不更新", "没更新", "催件", "催一下",
    ]
    # 可调用工具列表
    tools = [
        "get_tracking_info",
        "analyze_logistics",
        "report_logistics_issue",
        "get_order",
    ]

    # 查询物流并在需要时上报异常
    async def handle(self, query: str, context: dict[str, Any]) -> dict[str, Any]:
        """查询物流并在需要时上报异常，返回契约结构。"""
        tracking_no = self.tracking_no(query, context)
        order_no = self.order_no(query, context)
        customer_id = self.customer_id(context)
        # 优先按运单号或订单号查询轨迹，否则按客户ID查询
        calls: list[tuple[str, dict[str, Any]]] = [
            (
                "get_tracking_info",
                {
                    "tracking_no": tracking_no,
                    "order_no": order_no,
                    "customer_id": None if (tracking_no or order_no) else customer_id,
                },
            )
        ]
        results = self.run_tools(calls, context)
        tracking = self.first_data(results, "get_tracking_info")

        # 客户明确描述异常或系统判定异常时，追加异常上报
        wants_report = self.wants(
            query, "异常", "滞留", "丢件", "破损", "催", "投诉", "一直不动", "不更新", "太慢"
        )
        analysis = tracking.get("abnormal_analysis") or {}
        if wants_report or analysis.get("is_abnormal"):
            issue_type = self._issue_type(query)
            report_args: dict[str, Any] = {
                "tracking_no": tracking.get("tracking_no") or tracking_no,
                "order_no": None if tracking.get("tracking_no") else order_no,
                "issue_type": issue_type,
                "description": (query or "")[:200],
            }
            # 至少有运单号或订单号才上报
            if report_args.get("tracking_no") or report_args.get("order_no"):
                results += self.run_tools(
                    [("report_logistics_issue", report_args)], context, limit=1
                )

        summary = self._summary(results)
        data = self.merged_data(results)
        data["next_action"] = self._next_action(results)
        return self.build_response(summary, results, data)

    # ------------------------------------------------------------------ 辅助
    # 根据描述推断物流异常类型
    @staticmethod
    def _issue_type(query: str) -> str:
        text = query or ""
        if any(word in text for word in ("丢件", "丢失", "找不到")):
            return "lost"
        if any(word in text for word in ("破损", "损坏", "压坏")):
            return "damaged"
        if any(word in text for word in ("地址", "改派", "送错")):
            return "wrong_address"
        if any(word in text for word in ("拒收", "退回")):
            return "rejected"
        # 默认视为延误
        return "delay"

    # 汇总物流轨迹与异常上报结果
    def _summary(self, results: list[dict[str, Any]]) -> str:
        tracking = self.first_data(results, "get_tracking_info")
        parts: list[str] = []
        # 处理未查询到物流的情况
        if tracking.get("found") is False:
            parts.append(str(tracking.get("message") or "暂未查询到物流信息。"))
        elif tracking:
            parts.append(
                f"包裹 {tracking.get('tracking_no')}（{tracking.get('carrier')}）"
                f"当前状态为{self.status_label(tracking.get('status'))}，"
                f"最新位置：{tracking.get('current_location') or '待更新'}。"
            )
            # 展示最新一条物流轨迹
            events = tracking.get("events") or []
            if events:
                latest = events[-1]
                parts.append(
                    f"最新轨迹：{latest.get('time')} {latest.get('location', '')} "
                    f"{latest.get('description', '')}。"
                )
            # 系统判定异常时说明停滞时长
            analysis = tracking.get("abnormal_analysis") or {}
            if analysis.get("is_abnormal"):
                stale = analysis.get("stale_hours")
                parts.append(
                    "系统判断该包裹存在物流异常"
                    + (f"（已 {stale} 小时无更新）" if stale else "")
                    + "，建议尽快联系承运商核实。"
                )
            # 有预计送达时间则展示
            estimated = tracking.get("estimated_delivery_at")
            if estimated:
                parts.append(f"预计送达时间：{estimated}。")
        # 展示异常上报结果
        reported = self.first_data(results, "report_logistics_issue")
        if reported:
            if reported.get("reported"):
                parts.append(
                    f"已登记物流异常（异常单号 {reported.get('issue_no')}，"
                    f"类型：{reported.get('issue_label')}），"
                    "我们会联系承运商处理并同步进展。"
                )
            elif reported.get("message"):
                parts.append(str(reported["message"]))
        # 汇总失败信息
        errors = self.errors_text(results)
        if errors:
            parts.append(f"部分物流信息获取失败（{errors}）。")
        return "".join(parts) or "物流信息已查询完成。"

    # 根据执行结果给出下一步动作建议
    def _next_action(self, results: list[dict[str, Any]]) -> str:
        if self.first_data(results, "report_logistics_issue").get("reported"):
            return "异常已上报，建议同步创建工单并承诺 4 小时内反馈。"
        tracking = self.first_data(results, "get_tracking_info")
        analysis = tracking.get("abnormal_analysis") or {}
        if analysis.get("is_abnormal"):
            return "可询问客户是否授权上报异常并创建工单跟进。"
        return "告知客户物流正常，并给出预计送达时间。"
