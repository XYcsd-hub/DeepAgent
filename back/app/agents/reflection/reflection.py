"""结果反思：汇总执行校验结论，给出是否需要补充处理/转人工的建议。

本模块基于 ResultValidator 的校验结果，结合已生成回答的质量检查，
输出统一的反思结论（是否通过、问题列表、建议、置信度、是否重试/转人工）。

核心功能：
1. Reflection.reflect：调用校验器并对回答做长度、标点、工具名泄露等检查。
2. Reflection.should_escalate：判断是否需要转人工处理。
3. 提供进程内全局单例 reflection 供其它模块直接复用。

核心流程：
1. 基础结果校验（Reflection.reflect / ResultValidator.validate）
获取校验问题与建议
调用 validator.validate 传入 query、intent、plan、results 与 tool_calls，取得 valid、issues、suggestions 与 confidence。

2. 回答质量检查（Reflection.reflect）
补充回答层面问题
当提供 answer 时，检查长度是否过短、是否缺少句末标点、是否泄露 get_order 等内部工具名。

3. 汇总反思结论（Reflection.reflect）
计算重试与转人工标记
置信度低于 0.45 且校验不通过时标记 needs_retry 并追加建议；置信度低于 0.5 或存在问题则标记 needs_human，返回完整反思结构。

4. 判断是否转人工（should_escalate）
输出升级结论
检查 reflection.needs_human 且 confidence 小于 0.5 时返回 True。
"""

from __future__ import annotations

import logging
from typing import Any

from app.agents.reflection.result_validator import ResultValidator, result_validator

logger = logging.getLogger(__name__)


# 执行结果反思器
class Reflection:
    """执行结果反思器。"""

    # 初始化反思器（默认使用全局校验器）
    def __init__(self, validator: ResultValidator | None = None) -> None:
        self.validator = validator or result_validator

    # 对执行结果做反思校验
    def reflect(
        self,
        *,
        query: str,
        intent: str,
        plan: Any = None,
        results: list[dict[str, Any]] | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        answer: str | None = None,
    ) -> dict[str, Any]:
        """对执行结果做反思校验。"""
        # 先执行基础的结果校验，拿到问题与建议列表
        validation = self.validator.validate(
            query=query,
            intent=intent,
            plan=plan,
            results=results,
            tool_calls=tool_calls,
        )
        issues = list(validation.get("issues") or [])
        suggestions = list(validation.get("suggestions") or [])

        # 回答层面检查（若已生成回答）
        if answer is not None:
            text = (answer or "").strip()
            # 回答过短可能未有效回应客户
            if len(text) < 12:
                issues.append("回答内容过短，可能没有有效回应客户")
            # 缺少句末标点提示建议使用完整句子
            if not any(char in text for char in "。！？"):
                suggestions.append("回答建议使用完整句子并给出明确结论")
            # 回答中不应出现内部工具名
            for tool in ("get_order", "get_tracking_info", "create_refund"):
                if tool in text:
                    issues.append("回答不应暴露内部工具名")
                    break

        # 校验不通过且置信度很低时建议重试或转人工
        confidence = float(validation.get("confidence", 0.5))
        needs_retry = (not validation.get("valid")) and confidence < 0.45
        if needs_retry:
            suggestions.append("建议补充必要信息后重新执行，或直接转人工客服")
        return {
            "passed": bool(validation.get("valid")),
            "valid": bool(validation.get("valid")),
            "issues": issues,
            "suggestions": suggestions,
            "confidence": confidence,
            "coverage": validation.get("coverage", 1.0),
            "needs_retry": needs_retry,
            "needs_human": confidence < 0.5 or bool(issues),
            "validation": validation,
        }

    # 判断是否需要转人工
    def should_escalate(self, reflection: dict[str, Any]) -> bool:
        """是否需要转人工：校验不通过或置信度过低。"""
        return bool(reflection.get("needs_human")) and float(
            reflection.get("confidence", 1.0)
        ) < 0.5


# 全局反思器单例
reflection = Reflection()

# 模块导出列表
__all__ = ["Reflection", "reflection"]
