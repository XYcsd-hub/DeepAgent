"""
技能执行：把技能内容转换为可注入 Agent 上下文的工作流说明。

技能本质是提示词工作流，执行并不真正运行外部代码，而是把技能内容结构化后交给主控 Agent 消费。

核心功能：
1. execute()：返回技能执行计划（技能名、描述、指令全文、提取的步骤与上下文）。
2. _extract_steps()：从技能正文中提取编号或列表形式的步骤，最多保留 30 条。

核心流程：
1. 接收执行请求（SkillExecutor.execute）
组装技能执行计划
接收 SkillSpec 与可选上下文，调用步骤提取并返回包含技能名、描述、指令全文、步骤与上下文的字典。

2. 解析技能步骤（SkillExecutor._extract_steps）
提取正文中的步骤条目
逐行扫描技能正文，识别编号行与无序列表行，最多保留前 30 条步骤。

3. 提供全局执行器（skill_executor）
共享执行器单例
模块底部创建 SkillExecutor 全局单例，供 SkillManager 与其它模块直接复用。
"""

from __future__ import annotations

from typing import Any

from app.harness.skill_manager.skill_schema import SkillSpec


# 技能执行器：把技能内容整理为执行计划
class SkillExecutor:
    # 返回技能执行计划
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

    # 从技能正文中提取步骤列表
    @staticmethod
    def _extract_steps(content: str) -> list[str]:
        """从技能正文中提取步骤。"""
        steps: list[str] = []
        # 逐行扫描：识别编号行（如 1. / 1、）与无序列表行（- / *）
        for line in content.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if stripped[0].isdigit() and stripped[1:3] in (". ", "、", ".、"):
                steps.append(stripped)
            elif stripped.startswith(("- ", "* ")):
                steps.append(stripped[2:].strip())
        return steps[:30]


# 全局单例
skill_executor = SkillExecutor()
