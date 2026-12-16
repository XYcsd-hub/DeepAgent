"""
权限管理子包：访问策略、权限检查、角色与人工审批。

统一导出子模块的类与全局单例，方便其它模块直接从本包导入。

核心功能（对外导出）：
1. 访问策略：DEFAULT_ROLE_POLICIES、is_permitted。
2. 权限检查：PermissionChecker、permission_checker。
3. 权限管理：PermissionManager、permission_manager。
4. 角色管理：RoleManager、role_manager。
5. 人工审批：ApprovalManager、approval_manager。

核心流程：
1. 访问策略导入（access_policy）
加载默认角色策略
从 access_policy 导入 DEFAULT_ROLE_POLICIES 与 is_permitted，供其它模块使用。

2. 审批管理器导入（approval_manager）
导出人工审批能力
从 approval_manager 导入 ApprovalManager 类与全局单例 approval_manager。

3. 权限检查器导入（permission_checker）
导出上下文权限检查
从 permission_checker 导入 PermissionChecker 与全局单例 permission_checker。

4. 权限管理器导入（permission_manager）
导出统一权限管理
从 permission_manager 导入 PermissionManager 与全局单例 permission_manager。

5. 角色管理与符号声明（role_manager / __all__）
导出角色管理与公开接口
从 role_manager 导入 RoleManager 与 role_manager，并通过 __all__ 声明全部对外符号。
"""

from app.harness.permission_manager.access_policy import (
    DEFAULT_ROLE_POLICIES,
    is_permitted,
)
from app.harness.permission_manager.approval_manager import (
    ApprovalManager,
    approval_manager,
)
from app.harness.permission_manager.permission_checker import (
    PermissionChecker,
    permission_checker,
)
from app.harness.permission_manager.permission_manager import (
    PermissionManager,
    permission_manager,
)
from app.harness.permission_manager.role_manager import RoleManager, role_manager

# 对外公开的符号列表
__all__ = [
    "DEFAULT_ROLE_POLICIES",
    "is_permitted",
    "PermissionChecker",
    "permission_checker",
    "PermissionManager",
    "permission_manager",
    "RoleManager",
    "role_manager",
    "ApprovalManager",
    "approval_manager",
]
