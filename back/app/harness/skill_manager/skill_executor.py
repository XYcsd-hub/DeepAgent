"""技能执行：把技能内容转换为可注入 Agent 上下文的工作流说明。"""

from __future__ import annotations

from typing import Any

from app.harness.skill_manager.skill_schema import SkillSpec


class SkillExecutor:
    def execute(self, skill: SkillSpec, context: dict[str, Any] | None = None) -> dict[str, Any]:
        """返回技能执行计划；技能本质是提示词工作流，由主控 Agent 消费。"""
        steps = self._extract_steps(skill.content)
        return {
            "skill": skill.name,
            "description": skill.description,
            "instructions": skill.content,
            "steps": steps,
            "context": context or {},
        }

    @staticmethod
    def _extract_steps(content: str) -> list[str]:
        steps: list[str] = []
        for line in content.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if stripped[0].isdigit() and stripped[1:3] in (". ", "、", ".、"):
                steps.append(stripped)
            elif stripped.startswith(("- ", "* ")):
                steps.append(stripped[2:].strip())
        return steps[:30]


skill_executor = SkillExecutor()
