"""
权限统一管理：角色权限的查询、覆盖设置与快照。

以内存为准（进程内即时生效），数据库只作为可选持久化增强：
DB 不可用时所有操作仍然可用，只记录一次 warning。

核心功能：
1. 策略查询：is_allowed() / require() 按资源与动作判断权限，支持运行时覆盖。
2. 上下文检查：check() 转发 PermissionChecker 执行带上下文的检查。
3. 权限管理：get_role_permissions() / set_role_permissions() / reset_role_permissions()
   查询、设置与恢复角色权限。
4. 数据库 RBAC：refresh() / is_permission_allowed() / reload_from_db() 从 24 表加载并判定权限。
5. 快照：snapshot() 汇总角色、默认策略与覆盖项。

核心流程：
1. 策略模式解析（_patterns）
获取生效权限模式
优先读取运行时覆盖 _overrides，否则回落到 access_policy.permissions_for 提供的默认策略。

2. 资源动作判定（is_allowed / require）
校验角色资源权限
管理员或空资源直接放行，依次尝试 resource:action、resource 与单独 action 匹配模式；require 在无权时抛出 ForbiddenError。

3. 上下文检查转发（check）
委托权限检查器
把角色、权限与上下文转发给 PermissionChecker.check 执行判断。

4. 权限覆盖管理（get_role_permissions / set_role_permissions / reset_role_permissions）
维护角色权限配置
查询角色权限与来源，解析字典/列表形式的入参写入运行时覆盖并刷新时间，reset 删除覆盖恢复默认策略。

5. 数据库 RBAC 加载（refresh / is_permission_allowed / reload_from_db）
加载并判定数据库权限
从 24 表 Role、Permission、RolePermission 关联查询权限编码并缓存 30 秒，数据库不可用时告警一次；判定时按数据库 RBAC、运行时覆盖、内置策略依次匹配。

6. 快照汇总（snapshot）
输出权限体系状态
合并内置角色与覆盖角色，返回各角色详情、默认策略、覆盖项、数量与生成时间。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from app.core.constants import Roles
from app.core.exceptions import ForbiddenError
from app.harness.permission_manager.access_policy import (
    DEFAULT_ROLE_POLICIES,
    ROLE_LEVELS,
    is_permitted,
    matches_any,
    permissions_for,
)
from app.harness.permission_manager.permission_checker import (
    PermissionChecker,
    permission_checker,
)

logger = logging.getLogger(__name__)


# 当前 UTC ISO 时间
def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


# 权限管理器：运行时覆盖 + 默认策略
class PermissionManager:
    """权限管理器：运行时覆盖 + 默认策略。"""

    # 初始化线程锁、检查器、运行时覆盖与数据库 RBAC 缓存
    def __init__(self, checker: PermissionChecker | None = None) -> None:
        self._lock = threading.RLock()
        self._checker = checker or permission_checker
        self._overrides: dict[str, list[str]] = {}
        self._updated_at: dict[str, str] = {}
        self._db_permissions: dict[str, set[str]] = {}
        self._loaded_at: float = 0.0
        self._db_warned = False

    # ------------------------------------------------------------------ 策略
    # 获取角色当前生效的权限模式（覆盖优先）
    def _patterns(self, role: str) -> list[str]:
        """获取角色当前生效的权限模式（覆盖优先）。"""
        with self._lock:
            if role in self._overrides:
                return list(self._overrides[role])
        # 没有运行时覆盖时回落到内置默认策略
        return permissions_for(role)

    # 判断角色是否允许对资源执行某动作
    def is_allowed(self, role: str, resource: str, action: str = "execute") -> bool:
        """判断角色是否允许对资源执行某动作。

        会同时匹配 ``resource:action``、``resource``、``tool:resource``
        等常见写法，兼容工具名与业务资源两种调用方式。
        """
        try:
            role = str(role or "")
            resource = str(resource or "")
            action = str(action or "execute")
            # 管理员无条件放行；资源为空时视为通过
            if role == Roles.ADMIN:
                return True
            if not resource:
                return True
            patterns = self._patterns(role)
            # 同时匹配 ``resource:action``、``resource`` 与单独动作，
            # 便于业务资源与工具名两种调用方式复用同一套策略。
            candidates = [f"{resource}:{action}", resource, action]
            seen: set[str] = set()
            for candidate in candidates:
                if not candidate or candidate in seen:
                    continue
                seen.add(candidate)
                if matches_any(patterns, candidate):
                    return True
            return False
        except Exception:  # pragma: no cover
            return False

    # 校验权限，失败抛出 ForbiddenError
    def require(self, role: str, resource: str, action: str = "execute") -> None:
        """校验权限，失败抛出 :class:`ForbiddenError`。"""
        if not self.is_allowed(role, resource, action):
            raise ForbiddenError(f"角色 {role or 'unknown'} 无权执行 {resource}:{action}")

    # 带上下文的权限检查（转发 PermissionChecker）
    def check(
        self,
        role: str,
        permission: str,
        context: dict[str, Any] | None = None,
    ) -> bool:
        """带上下文的权限检查（转发 PermissionChecker）。"""
        return self._checker.check(role, permission, context)

    # ------------------------------------------------------------------ 查询
    # 获取角色权限详情（供权限管理页使用）
    def get_role_permissions(self, role: str) -> dict[str, Any]:
        """获取角色权限详情（供权限管理页使用）。"""
        role = str(role or "")
        with self._lock:
            overridden = role in self._overrides
            updated_at = self._updated_at.get(role)
            patterns = list(
                self._overrides.get(role) or permissions_for(role)
            )
        default_patterns = permissions_for(role)
        label = role
        # 尝试从角色管理器补充中文名称，异常不影响权限查询
        try:
            from app.harness.permission_manager.role_manager import role_manager

            meta = role_manager.get_role(role)
            if meta:
                label = str(meta.get("label") or role)
        except Exception:  # pragma: no cover - 角色模块异常不影响权限查询
            pass
        return {
            "role": role,
            "label": label,
            "level": ROLE_LEVELS.get(role, 0),
            "permissions": patterns,
            "default_permissions": default_patterns,
            "allow_all": "*" in patterns,
            "source": "override" if overridden else "default",
            "updated_at": updated_at,
            "exists": role in DEFAULT_ROLE_POLICIES or overridden,
        }

    # 设置角色权限（支持 {"permissions": [...]} 或权限开关字典）
    def set_role_permissions(self, role: str, permissions: dict[str, Any]) -> dict[str, Any]:
        """设置角色权限（支持 ``{"permissions": [...]}`` 或权限开关字典）。"""
        role = str(role or "").strip()
        if not role:
            raise ValueError("角色名称不能为空")
        if permissions is None:
            permissions = {}
        # 解析不同形态的入参为权限模式列表
        if isinstance(permissions, dict):
            raw = permissions.get("permissions")
            if isinstance(raw, (list, tuple)):
                patterns = [str(item) for item in raw if str(item).strip()]
            elif permissions.get("allow_all"):
                patterns = ["*"]
            else:
                # 以开关字典形式传入：取值为真的键作为权限名
                patterns = [
                    str(key)
                    for key, value in permissions.items()
                    if value and key not in {"role", "label", "updated_at"}
                ]
        elif isinstance(permissions, (list, tuple)):
            patterns = [str(item) for item in permissions if str(item).strip()]
        else:
            raise ValueError("permissions 必须是字典或列表")

        # 去重并保持顺序后写入运行时覆盖
        patterns = list(dict.fromkeys(patterns))
        with self._lock:
            self._overrides[role] = patterns
            self._updated_at[role] = _utcnow_iso()
        self._persist_db(role, patterns)
        logger.info("已更新角色权限: %s -> %s 条规则", role, len(patterns))
        return self.get_role_permissions(role)

    # 恢复角色默认策略
    def reset_role_permissions(self, role: str) -> dict[str, Any]:
        """恢复角色默认策略。"""
        role = str(role or "")
        with self._lock:
            self._overrides.pop(role, None)
            self._updated_at.pop(role, None)
        return self.get_role_permissions(role)

    # ------------------------------------------------------------------ 数据库 RBAC
    # 从 24 表 RBAC 加载角色权限（30 秒缓存）
    def refresh(self, force: bool = False) -> int:
        """从 24 表 RBAC 加载角色权限（30 秒缓存）。"""
        import time

        # 未强制刷新且距上次加载不足 30 秒时直接返回缓存数量
        with self._lock:
            if (
                not force
                and self._loaded_at
                and time.time() - self._loaded_at < 30
            ):
                return sum(len(items) for items in self._db_permissions.values())
        try:
            from sqlalchemy import select

            from app.database.postgres.connection import session_scope
            from app.database.postgres.models import Permission, Role, RolePermission

            # 关联查询角色与权限编码
            with session_scope() as session:
                rows = session.execute(
                    select(Role.role_code, Permission.permission_code)
                    .select_from(RolePermission)
                    .join(Role, Role.id == RolePermission.role_id)
                    .join(Permission, Permission.id == RolePermission.permission_id)
                ).all()
            # 按角色聚合权限编码集合
            loaded: dict[str, set[str]] = {}
            for role_code, permission_code in rows:
                loaded.setdefault(str(role_code), set()).add(
                    str(permission_code)
                )
            with self._lock:
                self._db_permissions = loaded
                self._loaded_at = time.time()
            return sum(len(items) for items in loaded.values())
        except Exception as exc:  # pragma: no cover - 依赖数据库环境
            # 数据库不可用时只告警一次，后续继续使用内置策略
            if not self._db_warned:
                logger.warning("从数据库加载角色权限失败，使用内置策略: %s", exc)
                self._db_warned = True
            return 0

    # 判断角色是否拥有权限：数据库 RBAC 优先，内置策略兜底
    def is_permission_allowed(self, role: str, permission: str) -> bool:
        """判断角色是否拥有权限：数据库 RBAC 优先，内置策略兜底。"""
        role = str(role or "")
        permission = str(permission or "")
        if role == Roles.ADMIN:
            return True
        if not role or not permission:
            return False
        self.refresh()
        with self._lock:
            db_codes = set(self._db_permissions.get(role, set()))
            overrides = list(self._overrides.get(role) or [])
        # 依次尝试数据库 RBAC、运行时覆盖与内置默认策略
        if db_codes and matches_any(list(db_codes), permission):
            return True
        if overrides and matches_any(overrides, permission):
            return True
        return is_permitted(role, permission)

    # ------------------------------------------------------------------ 持久化
    # 持久化权限覆盖（当前仅内存保存，占位实现）
    def _persist_db(self, role: str, patterns: list[str]) -> None:
        """Harness 权限覆盖保存在进程内；24 表 RBAC 由 permission_service 管理。"""
        return None

    # 强制从数据库重新加载角色权限
    def reload_from_db(self) -> int:
        """强制从数据库重新加载角色权限。"""
        return self.refresh(force=True)

    # ------------------------------------------------------------------ 快照
    # 权限体系快照（角色 + 默认策略 + 覆盖项）
    def snapshot(self) -> dict[str, Any]:
        """权限体系快照（角色 + 默认策略 + 覆盖项）。"""
        roles = sorted(
            set(DEFAULT_ROLE_POLICIES) | set(self._overrides),
        )
        with self._lock:
            overrides = {key: list(value) for key, value in self._overrides.items()}
        return {
            "roles": {role: self.get_role_permissions(role) for role in roles},
            "policies": {key: list(value) for key, value in DEFAULT_ROLE_POLICIES.items()},
            "overrides": overrides,
            "count": len(roles),
            "updated_at": _utcnow_iso(),
        }


# 全局单例：其它模块直接 ``from app.harness.permission_manager.permission_manager import permission_manager``
permission_manager = PermissionManager()
