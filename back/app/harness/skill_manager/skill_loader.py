"""
技能加载：扫描内置技能目录与模板目录下的 SKILL.md 文件。

默认扫描 ``app/skills/builtin/*/SKILL.md`` 与 ``app/skills/skill_templates/*/SKILL.md``，
同名技能以内置目录优先。

核心功能：
1. discover()：扫描内置与模板目录，解析全部技能并按名称去重（builtin 优先）。
2. load()：按技能名查找并返回对应的 SkillSpec。

核心流程：
1. 初始化扫描目录（SkillLoader.__init__）
确定内置技能根目录
默认使用常量 BUILTIN_DIR，也允许调用方传入自定义内置技能目录覆盖。

2. 扫描发现技能（SkillLoader.discover）
收集全部可用技能
依次遍历内置目录与模板目录下的 */SKILL.md，调用 load_skill_file 解析，解析失败跳过，并按名称去重且内置目录优先。

3. 按名称加载技能（SkillLoader.load）
查找单个技能定义
遍历 discover() 的结果，返回名称匹配的 SkillSpec，未找到时返回 None。

4. 提供全局加载器（skill_loader）
共享加载器单例
模块底部创建 SkillLoader 全局单例，供 SkillManager 懒加载时调用。
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.core.config import BACKEND_DIR
from app.harness.skill_manager.skill_schema import SkillSpec, load_skill_file

logger = logging.getLogger(__name__)

# 技能根目录
SKILLS_DIR = BACKEND_DIR / "app" / "skills"
# 内置技能目录
BUILTIN_DIR = SKILLS_DIR / "builtin"
# 技能模板目录
TEMPLATE_DIR = SKILLS_DIR / "skill_templates"


# 从文件系统加载技能定义
class SkillLoader:
    """从文件系统加载技能定义。"""

    # 初始化内置技能目录（可覆盖）
    def __init__(self, builtin_dir: Path | None = None) -> None:
        self.builtin_dir = builtin_dir or BUILTIN_DIR

    # 扫描目录发现全部技能
    def discover(self) -> list[SkillSpec]:
        """发现全部可用技能（内置目录优先于模板目录）。"""
        skills: dict[str, SkillSpec] = {}
        # 依次扫描内置目录与模板目录
        for directory in (self.builtin_dir, TEMPLATE_DIR):
            if not directory.exists():
                continue
            for path in sorted(directory.glob("*/SKILL.md")):
                skill = load_skill_file(path, fallback_name=path.parent.name)
                # 解析失败的技能文件直接跳过
                if skill is None:
                    continue
                # builtin 优先于模板
                skills.setdefault(skill.name, skill)
        return list(skills.values())

    # 按名称加载单个技能
    def load(self, name: str) -> SkillSpec | None:
        """按名称加载技能，未找到时返回 None。"""
        for skill in self.discover():
            if skill.name == name:
                return skill
        return None


# 全局单例
skill_loader = SkillLoader()
