"""工具结构定义：``ToolSpec`` 数据类与 ``@tool`` 注册装饰器。

业务工具（``app/tools/**``）只需在函数上使用 ``@tool(...)`` 装饰器，
即可自动注册到全局 ``tool_registry``，无需额外配置文件。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)

# 高风险等级：执行前需要人工审批
APPROVAL_RISK_LEVELS = ("high", "critical")


def _empty_parameters() -> dict[str, Any]:
    """默认的空参数 Schema。"""
    return {"type": "object", "properties": {}, "required": []}


@dataclass
class ToolSpec:
    """工具元数据描述（名称、说明、参数 JSON Schema、权限与风险等级）。"""

    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=_empty_parameters)
    permission: str = "tool:execute"
    risk_level: str = "low"
    tags: list[str] = field(default_factory=list)
    func: Callable[..., Any] | None = None

    @property
    def requires_approval(self) -> bool:
        """高风险工具需要人工审批。"""
        return str(self.risk_level).lower() in APPROVAL_RISK_LEVELS

    @property
    def keywords(self) -> list[str]:
        """工具标签（兼容部分上层按关键词过滤的用法）。"""
        return list(self.tags)

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典（不含 ``func``，可安全返回给前端）。"""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": dict(self.parameters or _empty_parameters()),
            "permission": self.permission,
            "risk_level": self.risk_level,
            "tags": list(self.tags),
            "requires_approval": self.requires_approval,
        }


def _normalize_parameters(parameters: dict[str, Any] | None) -> dict[str, Any]:
    """补齐参数 Schema 的 ``type`` / ``properties`` / ``required`` 字段。"""
    if not parameters:
        return _empty_parameters()
    schema = dict(parameters)
    schema.setdefault("type", "object")
    schema.setdefault("properties", {})
    schema.setdefault("required", [])
    return schema


def tool(
    name: str,
    description: str,
    parameters: dict[str, Any] | None = None,
    *,
    permission: str = "tool:execute",
    risk_level: str = "low",
    tags: list[str] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """工具注册装饰器。

    用法::

        @tool(
            name="get_order",
            description="查询订单详情",
            parameters={"type": "object", "properties": {"order_no": {"type": "string"}},
                        "required": ["order_no"]},
        )
        def get_order(order_no: str) -> dict:
            ...

    装饰后函数本身保持不变，同时挂载 ``__tool_spec__`` 属性并把
    :class:`ToolSpec` 注册进全局 ``tool_registry``。
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        spec = ToolSpec(
            name=str(name),
            description=str(description),
            parameters=_normalize_parameters(parameters),
            permission=permission or "tool:execute",
            risk_level=(risk_level or "low").lower(),
            tags=list(tags or []),
            func=func,
        )
        try:
            from app.harness.tool_manager.tool_registry import tool_registry

            tool_registry.register(spec)
        except Exception as exc:  # pragma: no cover - 注册失败不阻断工具模块导入
            logger.warning("工具注册失败(%s): %s", name, exc)
        try:
            setattr(func, "__tool_spec__", spec)
            setattr(func, "tool_spec", spec)
        except Exception:  # pragma: no cover - 内建函数不可设置属性
            pass
        return func

    return decorator


__all__ = ["ToolSpec", "tool", "APPROVAL_RISK_LEVELS"]
