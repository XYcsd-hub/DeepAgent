"""
技能结构定义与 SKILL.md 解析。

定义技能数据类 SkillSpec，并提供两项解析能力：
从 Markdown 文本中分离 YAML front matter 元数据，以及从技能文件读取完整定义。

核心功能：
1. SkillSpec：技能（提示词工作流）的数据结构，含名称、描述、正文、路径与元数据。
2. parse_front_matter()：解析 ``---`` 包裹的 front matter；优先 PyYAML，缺失时使用简易 key: value 解析。
3. load_skill_file()：读取 SKILL.md 文件并构造 SkillSpec，自动补全名称与描述。

核心流程：
1. 定义技能结构（SkillSpec / to_dict）
描述技能元数据与正文
使用 dataclass 保存名称、描述、正文、路径与元数据，to_dict() 转换为不含路径的对外字典。

2. 解析 front matter（parse_front_matter）
拆分元数据与正文
用正则匹配文件开头的 --- 包裹块，优先调用 PyYAML 解析，失败时按行解析 key: value 并兼容 [a, b] 列表写法。

3. 读取技能文件（load_skill_file）
构造 SkillSpec 实例
读取 SKILL.md 文本，解析 front matter 得到元数据与正文，名称按元数据、回退参数、父目录名依次补全，描述缺失时取正文首行非标题文本。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# 一个技能（提示词工作流）的完整描述
@dataclass
class SkillSpec:
    """一个技能（提示词工作流）的完整描述。"""

    name: str
    description: str = ""
    content: str = ""
    path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    # 转换为对外字典结构
    def to_dict(self) -> dict[str, Any]:
        """转换为对外字典结构。"""
        return {
            "name": self.name,
            "description": self.description,
            "content": self.content,
            "metadata": self.metadata,
        }


# front matter 正则：匹配开头的 ``---`` 元数据块与剩余正文
_FRONT_MATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)


# 解析 YAML front matter；无 PyYAML 时使用简易 key: value 解析
def parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """解析 YAML front matter；无 PyYAML 时使用简易 key: value 解析。"""
    match = _FRONT_MATTER_RE.match(text.strip())
    # 没有 front matter 时元数据为空，整段文本作为正文
    if not match:
        return {}, text.strip()
    raw_meta, body = match.group(1), match.group(2)
    # 优先使用 PyYAML 解析
    try:
        import yaml

        loaded = yaml.safe_load(raw_meta)
        if isinstance(loaded, dict):
            return loaded, body.strip()
    except Exception:
        pass
    # PyYAML 不可用或解析失败时，按行解析 key: value，并兼容 [a, b] 列表写法
    metadata: dict[str, Any] = {}
    for line in raw_meta.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key, value = key.strip(), value.strip()
        if value.startswith("[") and value.endswith("]"):
            metadata[key] = [
                item.strip().strip("'\"")
                for item in value[1:-1].split(",")
                if item.strip()
            ]
        else:
            metadata[key] = value.strip("'\"")
    return metadata, body.strip()


# 从 SKILL.md 读取技能定义
def load_skill_file(path: Path, fallback_name: str | None = None) -> SkillSpec | None:
    """从 SKILL.md 读取技能定义。"""
    # 文件读取失败时返回 None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    metadata, body = parse_front_matter(text)
    # 名称优先取元数据，其次回退参数与父目录名
    name = str(metadata.get("name") or fallback_name or path.parent.name)
    description = str(metadata.get("description") or "")
    # 元数据没有描述时，取正文中第一行非标题文本作为描述
    if not description:
        for line in body.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                description = stripped[:200]
                break
    return SkillSpec(
        name=name,
        description=description,
        content=body,
        path=str(path),
        metadata=metadata,
    )
