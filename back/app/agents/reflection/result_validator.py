"""任务结果验证：检查工具结果完整性、业务字段与步骤覆盖度。"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class ResultValidator:
    """结果校验器：给出 valid / issues / confidence。"""

    # 各意图关注的关键字段（工具返回 data 中的字段）
    _REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
        "order_inquiry": ("order_no", "status"),
        "payment_refund": ("order_no",),
        "logistics": ("tracking_no", "status"),
        "complaint_ticket": ("ticket_no",),
        "knowledge": ("results",),
        "account": ("customer_id", "member_level"),
    }

    def validate(
        self,
        *,
        query: str,
        intent: str,
        plan: Any = None,
        results: list[dict[str, Any]] | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """校验执行结果，返回结构化结论。"""
        results = list(results or [])
        tool_calls = list(tool_calls or [])
        issues: list[str] = []
        suggestions: list[str] = []
        score = 1.0

        successful_steps = [item for item in results if item.get("status") == "success"]
        failed_steps = [item for item in results if item.get("status") != "success"]
        successful_tools = [item for item in tool_calls if item.get("success")]
        failed_tools = [item for item in tool_calls if not item.get("success")]

        if not results:
            issues.append("没有执行任何计划步骤")
            score -= 0.6
        if not successful_steps:
            issues.append("所有执行步骤均失败")
            score -= 0.6
        elif failed_steps:
            issues.append(f"有 {len(failed_steps)} 个步骤执行失败")
            score -= 0.2 * len(failed_steps)
        if not successful_tools:
            issues.append("没有成功返回数据的工具调用")
            score -= 0.3
        if failed_tools:
            issues.append(f"有 {len(failed_tools)} 个工具调用失败")
            score -= 0.1 * min(len(failed_tools), 3)

        # 业务字段校验：成功工具返回 data 中是否包含关键字段
        required = self._REQUIRED_FIELDS.get(intent, ())
        merged_data = self._merge_data(successful_tools)
        if required and merged_data:
            missing = [field for field in required if merged_data.get(field) in (None, "", [], {})]
            # 工具本身声明 found=False 时用其 message 作为问题描述
            if missing and not self._explicitly_empty(merged_data):
                issues.append("结果缺少关键字段: " + ", ".join(missing))
                score -= 0.15

        flag_keys = ("found", "created", "updated", "modified", "cancelled", "assigned", "reported", "closed", "eligible")
        for item in successful_tools:
            data = item.get("data")
            if not isinstance(data, dict):
                continue
            for flag in flag_keys:
                if flag in data and data.get(flag) is False:
                    message = data.get("message") or f"{flag}=False"
                    issues.append(f"{item.get('tool')} 未成功：{message}")
                    score -= 0.2

        coverage = self._coverage(plan, results)
        if plan is not None and coverage < 1.0:
            issues.append(f"计划步骤覆盖率 {coverage:.0%}，存在未完成步骤")
            score -= 0.1 * (1 - coverage)

        if issues:
            suggestions.append("向客户说明已获取的信息与暂无法确认的部分")
            suggestions.append("必要时创建工单转人工跟进")
        confidence = max(0.05, min(1.0, round(score, 2)))
        valid = confidence >= 0.6 and bool(successful_steps)
        return {
            "valid": valid,
            "issues": issues,
            "confidence": confidence,
            "coverage": round(coverage, 4),
            "successful_steps": len(successful_steps),
            "failed_steps": len(failed_steps),
            "successful_tools": len(successful_tools),
            "failed_tools": len(failed_tools),
            "suggestions": suggestions,
        }

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _merge_data(tool_calls: list[dict[str, Any]]) -> dict[str, Any]:
        """合并多个成功工具的 data（浅合并，后者覆盖）。"""
        merged: dict[str, Any] = {}
        for item in tool_calls:
            data = item.get("data")
            if isinstance(data, dict):
                merged.update(data)
        return merged

    @staticmethod
    def _explicitly_empty(data: dict[str, Any]) -> bool:
        """工具已明确表示“查不到”，此时缺失字段不算异常。"""
        return data.get("found") is False or data.get("created") is False

    @staticmethod
    def _coverage(plan: Any, results: list[dict[str, Any]]) -> float:
        """计划步骤完成率。"""
        steps = getattr(plan, "steps", None)
        if not steps:
            return 1.0
        success = sum(1 for item in results if item.get("status") == "success")
        return min(1.0, success / len(steps))


result_validator = ResultValidator()

__all__ = ["ResultValidator", "result_validator"]
