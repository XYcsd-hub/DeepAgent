"""角色管理：内置角色的元信息、等级与默认权限。"""

from __future__ import annotations

import threading
from typing import Any

from app.core.constants import Roles
from app.harness.permission_manager.access_policy import (
    DEFAULT_ROLE_POLICIES,
    ROLE_LEVELS,
    is_known_role,
    permissions_for,
)

_ROLE_META: dict[str, dict[str, Any]] = {
    Roles.ADMIN: {
        "name": Roles.ADMIN,
        "label": "系统管理员",
        "description": "拥有全部权限，可管理用户、权限与审批",
        "level": ROLE_LEVELS[Roles.ADMIN],
    },
    Roles.SUPERVISOR: {
        "name": Roles.SUPERVISOR,
        "label": "客服主管",
        "description": "管理客服业务、工单分配与监控",
        "level": ROLE_LEVELS[Roles.SUPERVISOR],
    },
    Roles.AGENT: {
        "name": Roles.AGENT,
        "label": "客服专员",
        "description": "可查询业务数据、调用工具、处理工单与审批",
        "level": ROLE_LEVELS[Roles.AGENT],
    },
    Roles.TICKET_HANDLER: {
        "name": Roles.TICKET_HANDLER,
        "label": "工单处理人员",
        "description": "接收、处理、更新与关闭工单",
        "level": ROLE_LEVELS[Roles.TICKET_HANDLER],
    },
    Roles.CUSTOMER: {
        "name": Roles.CUSTOMER,
        "label": "客户",
        "description": "可发起咨询、查询本人订单与提交工单，写操作需审批",
        "level": ROLE_LEVELS[Roles.CUSTOMER],
    },
}


class RoleManager:
    """角色注册与查询（内置三角色，线程安全）。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._roles: dict[str, dict[str, Any]] = {
            name: dict(meta) for name, meta in _ROLE_META.items()
        }

    def list_roles(self) -> list[dict[str, Any]]:
        """列出全部角色（按等级降序）。"""
        with self._lock:
            items = [dict(item) for item in self._roles.values()]
        items.sort(key=lambda item: int(item.get("level") or 0), reverse=True)
        for item in items:
            item["permissions"] = permissions_for(item["name"])
            item["permission_count"] = len(DEFAULT_ROLE_POLICIES.get(item["name"], []))
        return items

    def get_role(self, role: str) -> dict[str, Any] | None:
        """获取单个角色信息。"""
        with self._lock:
            item = self._roles.get(str(role or ""))
            if item is None:
                return None
            result = dict(item)
        result["permissions"] = permissions_for(result["name"])
        return result

    def exists(self, role: str) -> bool:
        """角色是否存在。"""
        return is_known_role(role)

    def describe(self, role: str) -> str:
        """返回角色中文描述。"""
        item = self.get_role(role)
        return str(item.get("description", "")) if item else ""

    def default_permissions(self, role: str) -> list[str]:
        """返回角色默认权限模式。"""
        return permissions_for(role)

    def register(self, name: str, **meta: Any) -> dict[str, Any]:
        """注册自定义角色（扩展用）。"""
        name = str(name or "").strip()
        if not name:
            raise ValueError("角色名称不能为空")
        with self._lock:
            self._roles[name] = {
                "name": name,
                "label": meta.get("label") or name,
                "description": meta.get("description") or "",
                "level": int(meta.get("level") or 0),
            }
            return dict(self._roles[name])

    def snapshot(self) -> dict[str, Any]:
        """角色快照。"""
        roles = self.list_roles()
        return {
            "roles": roles,
            "count": len(roles),
            "levels": dict(ROLE_LEVELS),
        }


# 全局单例
role_manager = RoleManager()
