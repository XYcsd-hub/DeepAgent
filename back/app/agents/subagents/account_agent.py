"""客户与会员子 Agent：客户资料、会员权益查询与联系方式更新。"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.agents.subagents import BaseSubAgent

logger = logging.getLogger(__name__)

_NAME_RE = re.compile(r"(?:姓名|名字|改名|姓名改成)[^，。;；\n]{0,4}(?:是|为|改成|改为|：|:)?\s*([\u4e00-\u9fff]{2,6})")


class AccountAgent(BaseSubAgent):
    """客户与会员业务子 Agent。"""

    name = "account"
    description = "查询客户资料、会员等级与权益，协助更新客户联系方式"
    keywords = [
        "会员", "积分", "等级", "权益", "折扣", "升级", "客户资料", "我的资料",
        "手机号", "邮箱", "改名", "姓名", "账户", "账号", "绑定", "注销",
        "会员等级", "积分兑换", "我的信息",
    ]
    tools = ["get_customer_info", "get_membership", "update_customer_info"]

    async def handle(self, query: str, context: dict[str, Any]) -> dict[str, Any]:
        """查询客户/会员信息，必要时更新资料，返回契约结构。"""
        customer_id = self.customer_id(context)
        phone = self.extract_phone(query)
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

        if customer_id is not None:
            calls.append(("get_membership", {"customer_id": customer_id}))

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
            if len(arguments) > 1:
                calls.append(("update_customer_info", arguments))

        results = self.run_tools(calls, context)
        summary = self._summary(results)
        data = self.merged_data(results)
        data["next_action"] = self._next_action(results)
        return self.build_response(summary, results, data)

    # ------------------------------------------------------------------ 汇总
    def _summary(self, results: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        customer = self.first_data(results, "get_customer_info")
        if customer.get("found") is False:
            parts.append(str(customer.get("message") or "未找到匹配的客户资料。"))
        elif customer:
            parts.append(
                f"客户 {customer.get('name')}（编号 {customer.get('customer_no')}）"
                f"当前为{self.status_label(customer.get('member_level'))}，"
                f"积分 {customer.get('points', 0)}，累计消费 {customer.get('total_spent', 0)} 元。"
            )
            tags = customer.get("tags") or []
            if tags:
                parts.append("客户标签：" + "、".join(tags) + "。")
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
        errors = self.errors_text(results)
        if errors:
            parts.append(f"部分信息查询失败（{errors}）。")
        return "".join(parts) or "客户与会员信息已查询完成。"

    def _next_action(self, results: list[dict[str, Any]]) -> str:
        if self.first_data(results, "update_customer_info").get("updated"):
            return "资料已更新，提醒客户下次下单前核对收货信息。"
        customer = self.first_data(results, "get_customer_info")
        if customer.get("found"):
            return "可询问客户是否需要修改联系方式或了解升级方式。"
        return "请客户提供客户ID或手机号以便继续查询。"
