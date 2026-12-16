"""客户与会员子 Agent：客户资料、会员权益查询与联系方式更新。

负责处理会员等级、积分权益、客户资料查询以及手机号/邮箱/姓名更新等请求。

核心功能：
1. 定义 AccountAgent（name=account）的关键词与可用工具集合。
2. handle：查询客户资料与会员信息，识别修改意图时追加资料更新工具调用。
3. _summary / _next_action：将工具结果整理为中文摘要与下一步建议。

核心流程：
1. 解析客户标识（AccountAgent.handle）
确定查询与更新对象
从上下文读取 customer_id，并用 extract_phone 从客户原话提取手机号，作为查询客户资料的参数。

2. 组装工具调用（handle）
查询资料与会员权益
默认调用 get_customer_info；已知 customer_id 时追加 get_membership 查询会员等级、折扣与权益。

3. 资料更新（handle / _NAME_RE）
按需更新联系方式
存在修改意图且已定位客户时，解析新手机号、邮箱或姓名，至少有一个字段时追加 update_customer_info。

4. 结果汇总（_summary / _next_action）
生成摘要与建议
整理客户资料、会员权益、资料更新结果与失败信息为中文摘要，并根据 found/updated 状态给出下一步动作建议。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.agents.subagents import BaseSubAgent

logger = logging.getLogger(__name__)

# 从“姓名改成 xxx / 改名为 xxx”中提取新姓名
_NAME_RE = re.compile(r"(?:姓名|名字|改名|姓名改成)[^，。;；\n]{0,4}(?:是|为|改成|改为|：|:)?\s*([\u4e00-\u9fff]{2,6})")


# 客户与会员业务子 Agent
class AccountAgent(BaseSubAgent):
    """客户与会员业务子 Agent。"""

    # 子 Agent 名称
    name = "account"
    # 能力描述
    description = "查询客户资料、会员等级与权益，协助更新客户联系方式"
    # 业务域关键词
    keywords = [
        "会员", "积分", "等级", "权益", "折扣", "升级", "客户资料", "我的资料",
        "手机号", "邮箱", "改名", "姓名", "账户", "账号", "绑定", "注销",
        "会员等级", "积分兑换", "我的信息",
    ]
    # 可调用工具列表
    tools = ["get_customer_info", "get_membership", "update_customer_info"]

    # 查询客户/会员信息，必要时更新资料
    async def handle(self, query: str, context: dict[str, Any]) -> dict[str, Any]:
        """查询客户/会员信息，必要时更新资料，返回契约结构。"""
        customer_id = self.customer_id(context)
        phone = self.extract_phone(query)
        # 默认先查询客户资料（有客户ID用ID，否则用手机号）
        calls: list[tuple[str, dict[str, Any]]] = [
            (
                "get_customer_info",
                {
                    "customer_id": customer_id,
                    "phone": None if customer_id else phone,
                    "keyword": None,
                },
            )
        ]

        # 已知客户ID时同时查询会员权益
        if customer_id is not None:
            calls.append(("get_membership", {"customer_id": customer_id}))

        # 客户明确要求修改资料且已定位到客户时，解析新手机号/邮箱/姓名
        if customer_id is not None and self.wants(
            query, "修改", "更新", "改手机号", "换手机号", "改邮箱", "改名字", "改姓名"
        ):
            arguments: dict[str, Any] = {"customer_id": customer_id}
            new_phone = self.extract_phone(query)
            new_email = self.extract_email(query)
            name_match = _NAME_RE.search(query or "")
            if new_phone:
                arguments["phone"] = new_phone
            if new_email:
                arguments["email"] = new_email
            if name_match:
                arguments["name"] = name_match.group(1)
            # 至少要有一个待更新字段才执行更新工具
            if len(arguments) > 1:
                calls.append(("update_customer_info", arguments))

        results = self.run_tools(calls, context)
        summary = self._summary(results)
        data = self.merged_data(results)
        data["next_action"] = self._next_action(results)
        return self.build_response(summary, results, data)

    # ------------------------------------------------------------------ 汇总
    # 汇总客户资料、会员权益与更新结果
    def _summary(self, results: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        customer = self.first_data(results, "get_customer_info")
        # 处理查不到客户的情况
        if customer.get("found") is False:
            parts.append(str(customer.get("message") or "未找到匹配的客户资料。"))
        elif customer:
            parts.append(
                f"客户 {customer.get('name')}（编号 {customer.get('customer_no')}）"
                f"当前为{self.status_label(customer.get('member_level'))}，"
                f"积分 {customer.get('points', 0)}，累计消费 {customer.get('total_spent', 0)} 元。"
            )
            # 有客户标签时补充展示
            tags = customer.get("tags") or []
            if tags:
                parts.append("客户标签：" + "、".join(tags) + "。")
        # 补充会员权益、折扣与升级提示
        membership = self.first_data(results, "get_membership")
        if membership:
            benefits = membership.get("benefits") or []
            if benefits:
                parts.append(
                    f"{membership.get('label')}权益：{'、'.join(benefits[:4])}。"
                )
            discount = membership.get("discount")
            if discount and float(discount) < 1:
                parts.append(f"会员折扣 {round(float(discount) * 10, 1)} 折。")
            hint = membership.get("upgrade_hint")
            if hint:
                parts.append(f"升级提示：{hint}。")
        # 补充资料更新结果
        updated = self.first_data(results, "update_customer_info")
        if updated:
            if updated.get("updated"):
                parts.append(
                    "客户资料已更新："
                    + "、".join(updated.get("changed_fields") or [])
                    + "。"
                )
            elif updated.get("message"):
                parts.append(str(updated["message"]))
        # 汇总失败信息
        errors = self.errors_text(results)
        if errors:
            parts.append(f"部分信息查询失败（{errors}）。")
        return "".join(parts) or "客户与会员信息已查询完成。"

    # 根据执行结果给出下一步动作建议
    def _next_action(self, results: list[dict[str, Any]]) -> str:
        if self.first_data(results, "update_customer_info").get("updated"):
            return "资料已更新，提醒客户下次下单前核对收货信息。"
        customer = self.first_data(results, "get_customer_info")
        if customer.get("found"):
            return "可询问客户是否需要修改联系方式或了解升级方式。"
        return "请客户提供客户ID或手机号以便继续查询。"
