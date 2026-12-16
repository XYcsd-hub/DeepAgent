"""数据库结构初始化与 RBAC 种子数据。

用法：
    python scripts/init_db.py                  # 仅创建/核对 24 张表
    python scripts/init_db.py --seed           # 建表 + 补齐角色/权限/管理员
    python scripts/init_db.py --seed --reset-admin-password
    python scripts/init_db.py --drop --yes     # 删除全部表后重建（危险，仅开发/测试）

默认使用 back/.env 中的 PG_URL。生产库已有 24 张表，正常情况不要使用 --drop。

核心流程：
1. 参数解析（main / argparse）
解析初始化选项
解析 --seed、--reset-admin-password、--drop、--yes；使用 --drop 但缺少 --yes 时退出码为 2。

2. 表结构初始化（init_schema）
创建或重建 24 张表
校验 Base.metadata 表数等于 EXPECTED_TABLE_COUNT，生产环境禁止 --drop，随后执行 create_all（或先 drop_all）。

3. 角色与权限补齐（seed_rbac / _ensure_roles / _ensure_permissions）
写入 RBAC 目录数据
按 ROLE_DEFINITIONS 和 PERMISSION_DEFINITIONS 幂等创建缺失的角色与权限记录。

4. 角色权限关联（_ensure_role_permissions）
绑定默认权限
依据 DEFAULT_ROLE_PERMISSIONS，为各角色补齐缺失的 role_permissions 关联。

5. 管理员账号（_ensure_admin）
创建或重置管理员
按配置查找或创建 staff 管理员并赋予 admin 角色，支持 --reset-admin-password 重置为 .env 中的 ADMIN_PASSWORD。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

from sqlalchemy import func, or_, select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.rbac_catalog import (  # noqa: E402
    DEFAULT_ROLE_PERMISSIONS,
    PERMISSION_DEFINITIONS,
    ROLE_DEFINITIONS,
)
from app.core.security import hash_password  # noqa: E402
from app.database.postgres.base import EXPECTED_TABLE_COUNT, Base  # noqa: E402
from app.database.postgres.connection import get_engine, session_scope  # noqa: E402
from app.database.postgres.models import (  # noqa: E402
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
)


def init_schema(drop: bool = False) -> None:
    """创建 24 张规范表；``drop=True`` 时先删除（仅限非生产环境）。"""
    import app.database.postgres.models  # noqa: F401

    if len(Base.metadata.tables) != EXPECTED_TABLE_COUNT:
        raise RuntimeError(
            f"ORM 元数据包含 {len(Base.metadata.tables)} 张表，"
            f"预期 {EXPECTED_TABLE_COUNT} 张，拒绝执行。"
        )
    if drop:
        if settings.app_env == "production":
            raise RuntimeError("生产环境禁止执行 --drop")
        print("[!] 正在删除全部规范表 ...")
        Base.metadata.drop_all(bind=get_engine())
    Base.metadata.create_all(bind=get_engine())
    print(f"[+] 表结构已创建/核对：{settings.sqlalchemy_url.split('@')[-1]}")


def _ensure_roles(session) -> dict[str, Role]:
    roles: dict[str, Role] = {}
    for definition in ROLE_DEFINITIONS:
        role = session.execute(
            select(Role).where(Role.role_code == definition.code)
        ).scalar_one_or_none()
        if role is None:
            role = Role(
                role_code=definition.code,
                role_name=definition.name,
                description=definition.description,
            )
            session.add(role)
            session.flush()
        roles[definition.code] = role
    return roles


def _ensure_permissions(session) -> dict[str, Permission]:
    permissions: dict[str, Permission] = {}
    for definition in PERMISSION_DEFINITIONS:
        permission = session.execute(
            select(Permission).where(
                Permission.permission_code == definition.code
            )
        ).scalar_one_or_none()
        if permission is None:
            permission = Permission(
                permission_code=definition.code,
                permission_name=definition.name,
                resource=definition.resource,
                action=definition.action,
                description=definition.description or definition.name,
            )
            session.add(permission)
            session.flush()
        permissions[definition.code] = permission
    return permissions


def _ensure_role_permissions(
    session,
    roles: dict[str, Role],
    permissions: dict[str, Permission],
) -> None:
    existing = {
        (role_id, permission_id)
        for role_id, permission_id in session.execute(
            select(RolePermission.role_id, RolePermission.permission_id)
        ).all()
    }
    for role_code, permission_codes in DEFAULT_ROLE_PERMISSIONS.items():
        role = roles[role_code]
        for permission_code in permission_codes:
            permission = permissions[permission_code]
            key = (role.id, permission.id)
            if key not in existing:
                session.add(
                    RolePermission(role_id=role.id, permission_id=permission.id)
                )
                existing.add(key)


def _ensure_admin(
    session,
    roles: dict[str, Role],
    *,
    reset_password: bool,
) -> User:
    username = settings.admin_username.strip()
    email = (settings.admin_email or "").strip().lower() or None
    admin = session.execute(
        select(User).where(
            or_(
                func.lower(User.username) == username.lower(),
                func.lower(User.email) == email if email else False,
            )
        )
    ).scalars().first()

    if admin is None:
        admin = User(
            username=username,
            password_hash=hash_password(settings.admin_password),
            email=email,
            user_type="staff",
            status=1,
        )
        session.add(admin)
        session.flush()
    elif reset_password:
        admin.password_hash = hash_password(settings.admin_password)

    admin_role = roles["admin"]
    assigned = session.execute(
        select(UserRole).where(
            UserRole.user_id == admin.id,
            UserRole.role_id == admin_role.id,
        )
    ).scalar_one_or_none()
    if assigned is None:
        session.add(UserRole(user_id=admin.id, role_id=admin_role.id))
    return admin


def seed_rbac(*, reset_admin_password: bool = False) -> None:
    """幂等补齐角色、权限、角色权限与管理员账号。"""
    with session_scope() as session:
        roles = _ensure_roles(session)
        permissions = _ensure_permissions(session)
        _ensure_role_permissions(session, roles, permissions)
        admin = _ensure_admin(
            session,
            roles,
            reset_password=reset_admin_password,
        )
        print(
            "[+] RBAC 种子完成："
            f"{len(roles)} 个角色、{len(permissions)} 项权限，"
            f"管理员={admin.username!r}"
        )
        print("    管理员密码来自 .env 的 ADMIN_PASSWORD（不会在此输出）")


def seed_data(*, reset_admin_password: bool = False) -> None:
    """兼容旧调用：仅写入 RBAC 种子数据。"""
    seed_rbac(reset_admin_password=reset_admin_password)


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化数据库与 RBAC 种子数据")
    parser.add_argument("--seed", action="store_true", help="补齐角色/权限/管理员")
    parser.add_argument(
        "--reset-admin-password",
        action="store_true",
        help="将管理员密码重置为 .env 中的 ADMIN_PASSWORD",
    )
    parser.add_argument("--drop", action="store_true", help="先删除全部规范表（危险）")
    parser.add_argument("--yes", action="store_true", help="与 --drop 搭配确认执行")
    args = parser.parse_args()

    if args.drop and not args.yes:
        print("[!] --drop 会删除全部表，请同时传入 --yes 确认。")
        sys.exit(2)

    print(f"[*] 目标数据库: {settings.sqlalchemy_url.split('@')[-1]}")
    init_schema(drop=args.drop)
    if args.seed:
        seed_rbac(reset_admin_password=args.reset_admin_password)
    print("[OK] 完成")


if __name__ == "__main__":
    main()
