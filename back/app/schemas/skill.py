"""技能（Skill）相关的数据结构。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SkillOut(BaseModel):
    """技能描述结构。"""

    model_config = ConfigDict(extra="allow")

    name: str
    description: str = ""
    content: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class SkillReloadResult(BaseModel):
    """技能重新加载结果。"""

    total: int = 0
    items: list[SkillOut] = Field(default_factory=list)


__all__ = ["SkillOut", "SkillReloadResult"]
