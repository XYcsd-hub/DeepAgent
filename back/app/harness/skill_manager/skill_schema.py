"""技能结构定义与 SKILL.md 解析。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SkillSpec:
    """一个技能（提示词工作流）的完整描述。"""

    name: str
    description: str = ""
    content: str = ""
    path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "content": self.content,
            "metadata": self.metadata,
        }


_FRONT_MATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)


def parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """解析 YAML front matter；无 PyYAML 时使用简易 key: value 解析。"""
    match = _FRONT_MATTER_RE.match(text.strip())
    if not match:
        return {}, text.strip()
    raw_meta, body = match.group(1), match.group(2)
    try:
        import yaml

        loaded = yaml.safe_load(raw_meta)
        if isinstance(loaded, dict):
            return loaded, body.strip()
    except Exception:
        pass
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


def load_skill_file(path: Path, fallback_name: str | None = None) -> SkillSpec | None:
    """从 SKILL.md 读取技能定义。"""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    metadata, body = parse_front_matter(text)
    name = str(metadata.get("name") or fallback_name or path.parent.name)
    description = str(metadata.get("description") or "")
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
