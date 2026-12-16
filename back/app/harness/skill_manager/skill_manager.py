"""
技能统一管理：懒加载技能、提供查询、匹配、执行与快照接口。

首次访问时从加载器发现技能并注册到技能注册表，之后复用内存中的注册结果；
支持主动 reload() 清空并重新加载。

核心功能：
1. _ensure_loaded()：加锁懒加载技能，加载失败时记录告警并置空。
2. list_skills() / get_skill() / get() / get_content()：查询技能列表、字典或原始对象与正文。
3. match()：按问题与意图匹配技能，返回带匹配分数的技能字典。
4. execute()：执行技能并返回执行计划（未找到时返回 found=False 的结果）。
5. reload() / snapshot()：重新加载技能并列出现有技能数量与明细。

核心流程：
1. 懒加载技能（SkillManager._ensure_loaded）
首次访问时填充注册表
在锁内检查加载标记，通过 skill_loader.discover() 发现技能并批量注册到 skill_registry，加载失败时记录告警并置空。

2. 查询技能信息（list_skills / get_skill / get / get_content）
读取已注册技能
触发懒加载后，从 skill_registry 获取技能字典、原始对象或正文内容。

3. 匹配技能（SkillManager.match）
按问题与意图筛选技能
调用 skill_registry.match_with_scores 打分并取前 top_k 项，将分数保留两位小数后合并进技能字典返回。

4. 执行技能（SkillManager.execute）
生成技能执行计划
按名称获取技能对象后交给 skill_executor.execute，技能不存在时返回 found=False 的空结果，存在时补充 found=True。

5. 重载与快照（reload / snapshot）
维护技能管理状态
reload() 在锁内清空注册表并重置加载标记后重新加载；snapshot() 汇总技能数量与技能明细列表。
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from app.harness.skill_manager.skill_executor import skill_executor
from app.harness.skill_manager.skill_loader import skill_loader
from app.harness.skill_manager.skill_registry import skill_registry

logger = logging.getLogger(__name__)


# 技能管理器：懒加载并对外提供查询、匹配与执行能力
class SkillManager:
    # 初始化线程锁与加载状态标记
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._loaded = False

    # 首次访问时加载并注册全部技能
    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._loaded:
                return
            # 加载失败时置空技能列表并记录告警，不阻断调用
            try:
                skills = skill_loader.discover()
            except Exception as exc:  # pragma: no cover
                logger.warning("技能加载失败: %s", exc)
                skills = []
            skill_registry.register_many(skills)
            self._loaded = True

    # 列出全部技能字典
    def list_skills(self) -> list[dict[str, Any]]:
        """列出全部技能字典。"""
        self._ensure_loaded()
        return [skill.to_dict() for skill in skill_registry.list()]

    # 按名称获取技能字典
    def get_skill(self, name: str) -> dict[str, Any] | None:
        """按名称获取技能字典。"""
        self._ensure_loaded()
        skill = skill_registry.get(name)
        return skill.to_dict() if skill else None

    # 按名称获取技能原始对象
    def get(self, name: str):
        """按名称获取技能原始对象。"""
        self._ensure_loaded()
        return skill_registry.get(name)

    # 按名称获取技能正文内容
    def get_content(self, name: str) -> str:
        """按名称获取技能正文内容。"""
        skill = self.get(name)
        return skill.content if skill else ""

    # 按客户问题匹配技能，返回带 score 的技能字典列表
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

    # 执行指定技能并返回执行计划
    def execute(self, name: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        """执行指定技能并返回执行计划。"""
        skill = self.get(name)
        # 技能不存在时返回统一的未找到结构
        if skill is None:
            return {"skill": name, "found": False, "steps": [], "instructions": ""}
        result = skill_executor.execute(skill, context)
        result["found"] = True
        return result

    # 清空注册表并重新加载技能
    def reload(self) -> list[dict[str, Any]]:
        """清空注册表并重新加载技能。"""
        with self._lock:
            skill_registry.clear()
            self._loaded = False
        return self.list_skills()

    # 技能快照
    def snapshot(self) -> dict[str, Any]:
        """技能快照。"""
        skills = self.list_skills()
        return {"count": len(skills), "skills": skills}


# 全局单例
skill_manager = SkillManager()
