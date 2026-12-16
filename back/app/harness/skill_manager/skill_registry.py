"""
技能注册表：线程安全地保存已加载的技能对象，并提供关键词匹配。

核心功能：
1. register() / register_many()：注册单个或批量技能（按名称覆盖保存）。
2. get() / list() / names() / clear()：查询技能、列出全部、获取名称列表与清空注册表。
3. match_with_scores()：按关键词、技能名、意图打分，返回 (score, skill) 降序列表。
4. match()：只返回按相关度排序的技能对象列表。

核心流程：
1. 注册技能（register / register_many）
写入技能映射表
在 RLock 保护下将技能按名称存入 _skills 字典，同名技能直接覆盖，register_many 批量执行同样逻辑。

2. 查询与清空（get / list / names / clear）
读取或重置注册表
在锁内按名称获取技能、列出全部技能对象、返回排序后的名称列表，或清空全部已注册技能。

3. 打分匹配（match_with_scores）
计算技能相关度
对每个技能统计关键词命中（每个 2 分）、技能名命中（3 分）与意图完全匹配（2 分），仅保留得分大于 0 的技能并按分数降序截取 top_k。

4. 相关度查询（match）
返回匹配技能列表
调用 match_with_scores 并丢弃分数，仅按相关度顺序返回技能对象列表。
"""

from __future__ import annotations

import threading

from app.harness.skill_manager.skill_schema import SkillSpec


# 技能注册表：保存技能对象并提供匹配
class SkillRegistry:
    # 初始化线程锁与技能字典
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._skills: dict[str, SkillSpec] = {}

    # 注册单个技能（同名称覆盖）
    def register(self, skill: SkillSpec) -> None:
        """注册单个技能。"""
        with self._lock:
            self._skills[skill.name] = skill

    # 批量注册技能
    def register_many(self, skills: list[SkillSpec]) -> None:
        """批量注册技能。"""
        with self._lock:
            for skill in skills:
                self._skills[skill.name] = skill

    # 按名称获取技能
    def get(self, name: str) -> SkillSpec | None:
        """按名称获取技能。"""
        with self._lock:
            return self._skills.get(name)

    # 列出全部技能
    def list(self) -> list[SkillSpec]:
        """列出全部技能。"""
        with self._lock:
            return list(self._skills.values())

    # 按关键词/技能名/意图匹配技能，返回 (score, skill) 降序
    def match_with_scores(
        self, query: str, intent: str | None = None, top_k: int = 3
    ) -> list[tuple[float, SkillSpec]]:
        """按关键词/技能名/意图匹配技能，返回 (score, skill) 降序。"""
        text = str(query or "").lower()
        intent_value = str(intent or "").lower()
        scored: list[tuple[float, SkillSpec]] = []
        # 逐个技能计算匹配分数
        for skill in self.list():
            keywords = skill.metadata.get("keywords") or []
            # 兼容 YAML 中写成逗号分隔字符串的关键词
            if isinstance(keywords, str):
                keywords = [
                    item.strip() for item in keywords.split(",") if item.strip()
                ]
            score = 0.0
            # 每个关键词命中加 2 分
            for word in keywords:
                if str(word).lower() in text:
                    score += 2.0
            # 技能名命中加 3 分
            if skill.name and skill.name.lower() in text:
                score += 3.0
            intents = skill.metadata.get("intents") or []
            # 兼容逗号分隔字符串形式的意图列表
            if isinstance(intents, str):
                intents = [item.strip() for item in intents.split(",") if item.strip()]
            # 意图完全匹配加 2 分
            if intent_value and any(
                str(item).lower() == intent_value for item in intents
            ):
                score += 2.0
            # 只保留有分数的技能
            if score > 0:
                scored.append((score, skill))
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored[: max(1, int(top_k or 1))]

    # 匹配技能（按相关度排序）
    def match(
        self, query: str, intent: str | None = None, top_k: int = 3
    ) -> list[SkillSpec]:
        """匹配技能（按相关度排序）。"""
        return [
            skill for _, skill in self.match_with_scores(query, intent=intent, top_k=top_k)
        ]

    # 返回排序后的技能名列表
    def names(self) -> list[str]:
        """返回排序后的技能名列表。"""
        with self._lock:
            return sorted(self._skills)

    # 清空注册表
    def clear(self) -> None:
        """清空注册表。"""
        with self._lock:
            self._skills.clear()


# 全局单例
skill_registry = SkillRegistry()
