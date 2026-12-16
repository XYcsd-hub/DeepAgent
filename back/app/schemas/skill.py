"""技能（Skill）相关的数据结构。

定义技能描述输出与技能重新加载结果模型。

核心流程：
1. 技能描述输出（SkillOut）
序列化技能信息
允许额外字段以兼容扩展属性，包含 name、description、content 与 metadata 字典。

2. 重新加载结果（SkillReloadResult）
返回技能加载汇总
包含加载到的技能总数 total 与技能明细列表 items（SkillOut）。

3. 模块导出（__all__）
统一导出模型
通过 __all__ 导出 SkillOut 与 SkillReloadResult，供技能查询与重载接口使用。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# 技能描述输出
class SkillOut(BaseModel):
    """技能描述结构。"""

    # 允许额外字段以兼容技能扩展属性
    model_config = ConfigDict(extra="allow")

    name: str
    description: str = ""
    content: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


# 技能重新加载结果
class SkillReloadResult(BaseModel):
    """技能重新加载结果。"""

    # 加载到的技能总数及明细
    total: int = 0
    items: list[SkillOut] = Field(default_factory=list)


__all__ = ["SkillOut", "SkillReloadResult"]
