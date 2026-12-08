"""技能注册表。"""

from __future__ import annotations

import threading

from app.harness.skill_manager.skill_schema import SkillSpec


class SkillRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._skills: dict[str, SkillSpec] = {}

    def register(self, skill: SkillSpec) -> None:
        with self._lock:
            self._skills[skill.name] = skill

    def register_many(self, skills: list[SkillSpec]) -> None:
        with self._lock:
            for skill in skills:
                self._skills[skill.name] = skill

    def get(self, name: str) -> SkillSpec | None:
        with self._lock:
            return self._skills.get(name)

    def list(self) -> list[SkillSpec]:
        with self._lock:
            return list(self._skills.values())

    def match_with_scores(
        self, query: str, intent: str | None = None, top_k: int = 3
    ) -> list[tuple[float, SkillSpec]]:
        """按关键词/技能名/意图匹配技能，返回 (score, skill) 降序。"""
        text = str(query or "").lower()
        intent_value = str(intent or "").lower()
        scored: list[tuple[float, SkillSpec]] = []
        for skill in self.list():
            keywords = skill.metadata.get("keywords") or []
            if isinstance(keywords, str):
                keywords = [
                    item.strip() for item in keywords.split(",") if item.strip()
                ]
            score = 0.0
            for word in keywords:
                if str(word).lower() in text:
                    score += 2.0
            if skill.name and skill.name.lower() in text:
                score += 3.0
            intents = skill.metadata.get("intents") or []
            if isinstance(intents, str):
                intents = [item.strip() for item in intents.split(",") if item.strip()]
            if intent_value and any(
                str(item).lower() == intent_value for item in intents
            ):
                score += 2.0
            if score > 0:
                scored.append((score, skill))
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored[: max(1, int(top_k or 1))]

    def match(
        self, query: str, intent: str | None = None, top_k: int = 3
    ) -> list[SkillSpec]:
        """匹配技能（按相关度排序）。"""
        return [
            skill for _, skill in self.match_with_scores(query, intent=intent, top_k=top_k)
        ]

    def names(self) -> list[str]:
        with self._lock:
            return sorted(self._skills)

    def clear(self) -> None:
        with self._lock:
            self._skills.clear()


skill_registry = SkillRegistry()
