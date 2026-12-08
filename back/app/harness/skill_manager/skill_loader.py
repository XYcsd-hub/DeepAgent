"""技能加载：扫描 app/skills/builtin/*/SKILL.md。"""

from __future__ import annotations

import logging
from pathlib import Path

from app.core.config import BACKEND_DIR
from app.harness.skill_manager.skill_schema import SkillSpec, load_skill_file

logger = logging.getLogger(__name__)

SKILLS_DIR = BACKEND_DIR / "app" / "skills"
BUILTIN_DIR = SKILLS_DIR / "builtin"
TEMPLATE_DIR = SKILLS_DIR / "skill_templates"


class SkillLoader:
    """从文件系统加载技能定义。"""

    def __init__(self, builtin_dir: Path | None = None) -> None:
        self.builtin_dir = builtin_dir or BUILTIN_DIR

    def discover(self) -> list[SkillSpec]:
        skills: dict[str, SkillSpec] = {}
        for directory in (self.builtin_dir, TEMPLATE_DIR):
            if not directory.exists():
                continue
            for path in sorted(directory.glob("*/SKILL.md")):
                skill = load_skill_file(path, fallback_name=path.parent.name)
                if skill is None:
                    continue
                # builtin 优先于模板
                skills.setdefault(skill.name, skill)
        return list(skills.values())

    def load(self, name: str) -> SkillSpec | None:
        for skill in self.discover():
            if skill.name == name:
                return skill
        return None


skill_loader = SkillLoader()
