"""
技能管理子包：技能结构定义、加载、注册、执行与统一管理。

统一导出技能相关类、全局单例与解析工具，方便其它模块直接从本包导入。

核心功能（对外导出）：
1. 技能结构：SkillSpec、parse_front_matter。
2. 技能加载：SkillLoader、skill_loader。
3. 技能注册：SkillRegistry、skill_registry。
4. 技能执行：SkillExecutor、skill_executor。
5. 技能管理：SkillManager、skill_manager。

核心流程：
1. 导出技能结构（SkillSpec / parse_front_matter）
提供技能数据模型与解析工具
从 skill_schema 导入技能结构定义与 front matter 解析函数，供上层使用。

2. 导出加载与注册（SkillLoader / SkillRegistry）
暴露技能发现与注册能力
从 skill_loader、skill_registry 导入加载器与注册表类及全局单例，统一管理技能注册。

3. 导出执行与管理（SkillExecutor / SkillManager）
提供技能执行与统一管理入口
从 skill_executor、skill_manager 导入执行器与管理器类及全局单例，对外提供技能执行与查询能力。

4. 声明公开符号（__all__）
限定包对外导出内容
通过 __all__ 列出本包公开导出的类、单例与解析函数名称。
"""

from app.harness.skill_manager.skill_executor import SkillExecutor, skill_executor
from app.harness.skill_manager.skill_loader import SkillLoader, skill_loader
from app.harness.skill_manager.skill_manager import SkillManager, skill_manager
from app.harness.skill_manager.skill_registry import SkillRegistry, skill_registry
from app.harness.skill_manager.skill_schema import SkillSpec, parse_front_matter

# 对外公开的符号列表
__all__ = [
    "SkillSpec",
    "parse_front_matter",
    "SkillLoader",
    "skill_loader",
    "SkillRegistry",
    "skill_registry",
    "SkillExecutor",
    "skill_executor",
    "SkillManager",
    "skill_manager",
]
