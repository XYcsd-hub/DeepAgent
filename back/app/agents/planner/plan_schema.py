"""任务计划结构：``PlanStep`` / ``Plan`` 数据类与序列化/校验工具。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

VALID_ACTIONS = ("read", "write", "analyze")


@dataclass
class PlanStep:
    """计划中的单个步骤。"""

    step: int
    title: str
    agent: str
    action: str = "read"
    tools: list[str] = field(default_factory=list)
    depends_on: list[int] = field(default_factory=list)
    status: str = "pending"

    def __post_init__(self) -> None:
        self.step = int(self.step)
        self.title = str(self.title or "").strip() or f"步骤{self.step}"
        self.agent = str(self.agent or "").strip()
        self.action = self.action if self.action in VALID_ACTIONS else "read"
        self.tools = [str(item) for item in (self.tools or []) if str(item).strip()]
        self.depends_on = [int(item) for item in (self.depends_on or [])]
        if self.status not in {"pending", "running", "success", "failed", "skipped"}:
            self.status = "pending"

    def to_dict(self) -> dict[str, Any]:
        """序列化（契约中的 plan 元素字段均包含）。"""
        return {
            "step": self.step,
            "title": self.title,
            "agent": self.agent,
            "action": self.action,
            "tools": list(self.tools),
            "depends_on": list(self.depends_on),
            "status": self.status,
        }

    @classmethod
    def from_dict(
        cls, payload: dict[str, Any], *, step: int | None = None
    ) -> "PlanStep":
        """从 dict / LLM JSON 构造步骤。"""
        return cls(
            step=int(payload.get("step") or step or 0),
            title=str(payload.get("title") or payload.get("name") or ""),
            agent=str(payload.get("agent") or payload.get("subagent") or ""),
            action=str(payload.get("action") or "read"),
            tools=list(payload.get("tools") or []),
            depends_on=list(payload.get("depends_on") or []),
            status=str(payload.get("status") or "pending"),
        )


@dataclass
class Plan:
    """完整任务计划。"""

    intent: str
    summary: str
    steps: list[PlanStep] = field(default_factory=list)
    rationale: str = ""
    source: str = "rule"

    def __post_init__(self) -> None:
        self.intent = str(self.intent or "general")
        self.summary = str(self.summary or "")
        # 重新编号，保证 step 连续且从 1 开始
        for index, step in enumerate(self.steps, start=1):
            step.step = index
        self.steps = self.steps[:4]

    def to_dict(self) -> dict[str, Any]:
        """序列化完整计划。"""
        return {
            "intent": self.intent,
            "summary": self.summary,
            "rationale": self.rationale,
            "source": self.source,
            "steps": [step.to_dict() for step in self.steps],
        }

    def public_steps(self) -> list[dict[str, Any]]:
        """契约要求的公开计划结构（含状态）。"""
        return [
            {
                "step": step.step,
                "title": step.title,
                "agent": step.agent,
                "action": step.action,
                "status": step.status,
            }
            for step in self.steps
        ]

    @property
    def agents(self) -> list[str]:
        """计划涉及的去重子 Agent 列表。"""
        seen: list[str] = []
        for step in self.steps:
            if step.agent and step.agent not in seen:
                seen.append(step.agent)
        return seen

    def levels(self) -> list[list[PlanStep]]:
        """按依赖关系分层，供 Executor 并行调度。"""
        remaining = list(self.steps)
        completed: set[int] = set()
        levels: list[list[PlanStep]] = []
        while remaining:
            ready = [
                step
                for step in remaining
                if all(dependency in completed for dependency in step.depends_on)
            ]
            if not ready:
                ready = [remaining[0]]
            levels.append(ready)
            for step in ready:
                completed.add(step.step)
                remaining.remove(step)
        return levels

    @classmethod
    def from_dict(
        cls, payload: dict[str, Any], *, source: str = "llm"
    ) -> "Plan":
        """从 dict / LLM JSON 构造计划。"""
        steps = [
            PlanStep.from_dict(item, step=index)
            for index, item in enumerate(payload.get("steps") or [], start=1)
            if isinstance(item, dict)
        ]
        return cls(
            intent=str(payload.get("intent") or "general"),
            summary=str(payload.get("summary") or ""),
            steps=steps,
            rationale=str(payload.get("rationale") or ""),
            source=source,
        )


__all__ = ["PlanStep", "Plan", "VALID_ACTIONS"]
