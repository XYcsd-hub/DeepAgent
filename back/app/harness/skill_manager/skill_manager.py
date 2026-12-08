"""技能统一管理。"""

from __future__ import annotations

import logging
import threading
from typing import Any

from app.harness.skill_manager.skill_executor import skill_executor
from app.harness.skill_manager.skill_loader import skill_loader
from app.harness.skill_manager.skill_registry import skill_registry

logger = logging.getLogger(__name__)


class SkillManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._loaded = False

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._loaded:
                return
            try:
                skills = skill_loader.discover()
            except Exception as exc:  # pragma: no cover
                logger.warning("技能加载失败: %s", exc)
                skills = []
            skill_registry.register_many(skills)
            self._loaded = True

    def list_skills(self) -> list[dict[str, Any]]:
        self._ensure_loaded()
        return [skill.to_dict() for skill in skill_registry.list()]

    def get_skill(self, name: str) -> dict[str, Any] | None:
        self._ensure_loaded()
        skill = skill_registry.get(name)
        return skill.to_dict() if skill else None

    def get(self, name: str):
        self._ensure_loaded()
        return skill_registry.get(name)

    def get_content(self, name: str) -> str:
        skill = self.get(name)
        return skill.content if skill else ""

    def match(
        self, query: str, intent: str | None = None, top_k: int = 3
    ) -> list[dict[str, Any]]:
        """按客户问题匹配技能，返回带 score 的技能字典列表。"""
        self._ensure_loaded()
        return [
            {**skill.to_dict(), "score": round(score, 2)}
            for score, skill in skill_registry.match_with_scores(
                query, intent=intent, top_k=top_k
            )
        ]

    def execute(self, name: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        skill = self.get(name)
        if skill is None:
            return {"skill": name, "found": False, "steps": [], "instructions": ""}
        result = skill_executor.execute(skill, context)
        result["found"] = True
        return result

    def reload(self) -> list[dict[str, Any]]:
        with self._lock:
            skill_registry.clear()
            self._loaded = False
        return self.list_skills()

    def snapshot(self) -> dict[str, Any]:
        skills = self.list_skills()
        return {"count": len(skills), "skills": skills}


skill_manager = SkillManager()
