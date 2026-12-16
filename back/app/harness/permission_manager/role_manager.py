"""
角色管理：内置角色的元信息、等级与默认权限。

角色元数据集中定义在 _ROLE_META 中，运行时复制到 RoleManager 内部字典，
支持查询、描述、注册自定义角色以及输出角色快照。

核心功能：
1. list_roles()：按等级降序列出全部角色，并补全默认权限与权限数量。
2. get_role()：查询单个角色信息（含默认权限）。
3. exists() / describe() / default_permissions()：角色存在性、中文描述与默认权限查询。
4. register()：注册自定义角色（扩展用）。
5. snapshot()：输出角色列表、数量与等级映射快照。

核心流程：
1. 内置角色初始化（_ROLE_META / RoleManager.__init__）
装载角色元信息
定义管理员、主管、客服专员、工单处理人员与客户的中文标签、描述与等级，并在初始化时复制到内部字典。

2. 角色列表查询（list_roles / get_role）
读取角色信息
按等级降序列出角色并补充默认权限与权限数量，get_role 返回单个角色及其默认权限模式。

3. 角色属性查询（exists / describe / default_permissions）
查询角色属性
通过 is_known_role 判断角色是否存在，describe 返回中文描述，default_permissions 返回默认权限模式。

4. 自定义角色注册（RoleManager.register）
扩展角色集合
校验名称非空后写入名称、标签、描述与等级，返回新角色字典。

5. 角色快照（snapshot）
输出角色体系快照
汇总 list_roles 结果、角色总数与 ROLE_LEVELS 等级映射。
"""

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

# 内置角色元信息：role -> 角色名称、中文标签、描述与等级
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


# 角色注册与查询（内置三角色，线程安全）
class RoleManager:
    """角色注册与查询（内置三角色，线程安全）。"""

    # 初始化线程锁并复制内置角色元信息
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._roles: dict[str, dict[str, Any]] = {
            name: dict(meta) for name, meta in _ROLE_META.items()
        }

    # 列出全部角色（按等级降序）
    def list_roles(self) -> list[dict[str, Any]]:
        """列出全部角色（按等级降序）。"""
        with self._lock:
            items = [dict(item) for item in self._roles.values()]
        items.sort(key=lambda item: int(item.get("level") or 0), reverse=True)
        # 为每个角色补充默认权限与权限数量
        for item in items:
            item["permissions"] = permissions_for(item["name"])
            item["permission_count"] = len(DEFAULT_ROLE_POLICIES.get(item["name"], []))
        return items

    # 获取单个角色信息
    def get_role(self, role: str) -> dict[str, Any] | None:
        """获取单个角色信息。"""
        with self._lock:
            item = self._roles.get(str(role or ""))
            if item is None:
                return None
            result = dict(item)
        # 补充默认权限模式
        result["permissions"] = permissions_for(result["name"])
        return result

    # 角色是否存在
    def exists(self, role: str) -> bool:
        """角色是否存在。"""
        return is_known_role(role)

    # 返回角色中文描述
    def describe(self, role: str) -> str:
        """返回角色中文描述。"""
        item = self.get_role(role)
        return str(item.get("description", "")) if item else ""

    # 返回角色默认权限模式
    def default_permissions(self, role: str) -> list[str]:
        """返回角色默认权限模式。"""
        return permissions_for(role)

    # 注册自定义角色（扩展用）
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

    # 角色快照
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
