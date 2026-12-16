"""任务结果验证：检查工具结果完整性、业务字段与步骤覆盖度。

本模块通过扣分制对一次客服任务的执行结果进行量化校验，输出是否有效、
问题列表、置信度与计划步骤覆盖率，供反思与降级逻辑决策。

核心功能：
1. 统计步骤与工具调用的成功/失败情况并累计扣分。
2. 按意图校验成功工具返回数据中的关键业务字段是否齐全。
3. 检查工具返回中的成功标志位（如 found/created/eligible）是否为 False。
4. 计算计划步骤覆盖率，并给出 valid/confidence/issues/suggestions 结论。

核心流程：
1. 步骤与工具统计扣分（ResultValidator.validate）
评估执行完整性
拆分成功/失败的计划步骤与工具调用，按缺失或失败数量扣分并记录问题。

2. 业务字段校验（validate / _merge_data）
检查关键返回字段
按意图从 _REQUIRED_FIELDS 取所需字段，合并成功工具的 data 后检查缺失项；若 found/created 明确为 False 则不计异常。

3. 成功标志位检查（validate）
识别未成功操作
检查成功工具 data 中的 found、created、eligible 等标志位，为 False 时记录问题并扣分。

4. 步骤覆盖率计算（_coverage）
衡量计划完成度
用成功步骤数除以计划步骤总数得到覆盖率，无计划或步骤时视为 1.0，不足 1.0 时扣分。

5. 生成校验结论（validate）
输出有效性判定
把得分限制在 0.05~1.0 作为 confidence，达到 0.6 且存在成功步骤时 valid 为 True，并返回问题、建议与统计明细。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


# 任务结果校验器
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

    # 校验执行结果并返回结构化结论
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

        # 分别拆分成功与失败的步骤、工具调用
        successful_steps = [item for item in results if item.get("status") == "success"]
        failed_steps = [item for item in results if item.get("status") != "success"]
        successful_tools = [item for item in tool_calls if item.get("success")]
        failed_tools = [item for item in tool_calls if not item.get("success")]

        # 根据步骤与工具执行情况扣分并记录问题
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

        # 检查工具返回的成功标志位是否为 False（表示操作未成功）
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

        # 计划步骤覆盖率不足时扣分
        coverage = self._coverage(plan, results)
        if plan is not None and coverage < 1.0:
            issues.append(f"计划步骤覆盖率 {coverage:.0%}，存在未完成步骤")
            score -= 0.1 * (1 - coverage)

        # 存在问题则给出面向客户的缓解建议
        if issues:
            suggestions.append("向客户说明已获取的信息与暂无法确认的部分")
            suggestions.append("必要时创建工单转人工跟进")
        # 置信度限制在 0.05~1.0；达到 0.6 且有成功步骤才判定有效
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
    # 合并多个成功工具的 data 字段
    @staticmethod
    def _merge_data(tool_calls: list[dict[str, Any]]) -> dict[str, Any]:
        """合并多个成功工具的 data（浅合并，后者覆盖）。"""
        merged: dict[str, Any] = {}
        for item in tool_calls:
            data = item.get("data")
            if isinstance(data, dict):
                merged.update(data)
        return merged

    # 判断工具是否已明确表示“查不到/未创建”
    @staticmethod
    def _explicitly_empty(data: dict[str, Any]) -> bool:
        """工具已明确表示“查不到”，此时缺失字段不算异常。"""
        return data.get("found") is False or data.get("created") is False

    # 计算计划步骤完成率
    @staticmethod
    def _coverage(plan: Any, results: list[dict[str, Any]]) -> float:
        """计划步骤完成率。"""
        # 没有计划或计划无步骤时视为全部覆盖
        steps = getattr(plan, "steps", None)
        if not steps:
            return 1.0
        success = sum(1 for item in results if item.get("status") == "success")
        return min(1.0, success / len(steps))


# 全局结果校验器单例
result_validator = ResultValidator()

# 模块导出列表
__all__ = ["ResultValidator", "result_validator"]
