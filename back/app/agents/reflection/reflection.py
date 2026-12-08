"""结果反思：汇总执行校验结论，给出是否需要补充处理/转人工的建议。"""

from __future__ import annotations

import logging
from typing import Any

from app.agents.reflection.result_validator import ResultValidator, result_validator

logger = logging.getLogger(__name__)


class Reflection:
    """执行结果反思器。"""

    def __init__(self, validator: ResultValidator | None = None) -> None:
        self.validator = validator or result_validator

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
            if len(text) < 12:
                issues.append("回答内容过短，可能没有有效回应客户")
            if not any(char in text for char in "。！？"):
                suggestions.append("回答建议使用完整句子并给出明确结论")
            for tool in ("get_order", "get_tracking_info", "create_refund"):
                if tool in text:
                    issues.append("回答不应暴露内部工具名")
                    break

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

    def should_escalate(self, reflection: dict[str, Any]) -> bool:
        """是否需要转人工：校验不通过或置信度过低。"""
        return bool(reflection.get("needs_human")) and float(
            reflection.get("confidence", 1.0)
        ) < 0.5


reflection = Reflection()

__all__ = ["Reflection", "reflection"]
