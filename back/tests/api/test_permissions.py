"""RBAC 权限接口测试。

核心流程：
1. 角色与权限列表（test_admin_lists_roles / test_admin_lists_permissions / test_get_role_permissions）
验证 RBAC 基础查询
管理员 GET roles 断言 total=5 且包含五种角色，GET permissions 断言 total≥20，GET admin 角色权限断言包含 system:user:write。

2. 更新角色权限（test_update_role_permissions）
验证权限变更与校验
数据库创建临时 Role 后 PUT 其 permissions 为 order:read 与 ticket:read 断言生效，再提交 not:exist 断言 400，finally 删除临时角色。

3. 客户越权拒绝（test_customer_cannot_manage_roles）
验证角色管理鉴权
注册普通客户账号并以 Bearer token GET /api/v1/permissions/roles，断言返回 403。

4. 审批接口（test_approvals）
验证审批列表与批准
通过 approval_manager.request 创建高风险审批，GET /api/v1/permissions/approvals 断言 total≥1，POST approve 断言 status 为 approved。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database.postgres.connection import session_scope
from app.database.postgres.models import Role


def test_admin_lists_roles(client: TestClient, auth_headers: dict) -> None:
    response = client.get("/api/v1/permissions/roles", headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["total"] == 5
    codes = {item["role_code"] for item in data["items"]}
    assert {"admin", "supervisor", "agent", "ticket_handler", "customer"} <= codes


def test_admin_lists_permissions(client: TestClient, auth_headers: dict) -> None:
    response = client.get("/api/v1/permissions/permissions", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["total"] >= 20


def test_get_role_permissions(client: TestClient, auth_headers: dict) -> None:
    response = client.get(
        "/api/v1/permissions/roles/admin/permissions", headers=auth_headers
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["role"] == "admin"
    assert "system:user:write" in data["permissions"]


def test_update_role_permissions(client: TestClient, auth_headers: dict) -> None:
    code = f"tmp_role_{uuid.uuid4().hex[:8]}"
    with session_scope() as session:
        session.add(Role(role_code=code, role_name="临时角色"))
    try:
        response = client.put(
            f"/api/v1/permissions/roles/{code}/permissions",
            headers=auth_headers,
            json={"permissions": ["order:read", "ticket:read"]},
        )
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert set(data["permissions"]) == {"order:read", "ticket:read"}

        invalid = client.put(
            f"/api/v1/permissions/roles/{code}/permissions",
            headers=auth_headers,
            json={"permissions": ["not:exist"]},
        )
        assert invalid.status_code == 400
    finally:
        with session_scope() as session:
            role = session.execute(
                select(Role).where(Role.role_code == code)
            ).scalar_one_or_none()
            if role is not None:
                session.delete(role)


def test_customer_cannot_manage_roles(client: TestClient) -> None:
    suffix = uuid.uuid4().hex[:8]
    register = client.post(
        "/api/v1/auth/register",
        json={
            "username": f"rbac_{suffix}",
            "email": f"rbac_{suffix}@example.com",
            "password": "customer123",
        },
    )
    token = register.json()["data"]["access_token"]
    response = client.get(
        "/api/v1/permissions/roles",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


def test_approvals(client: TestClient, auth_headers: dict) -> None:
    from app.harness.permission_manager.approval_manager import approval_manager

    approval = approval_manager.request(
        "create_refund",
        {"order_no": "ORD-APPROVAL-TEST"},
        reason="测试审批",
        risk_level="high",
    )
    listing = client.get("/api/v1/permissions/approvals", headers=auth_headers)
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] >= 1

    decide = client.post(
        f"/api/v1/permissions/approvals/{approval['approval_no']}/approve",
        headers=auth_headers,
        json={"comment": "ok"},
    )
    assert decide.status_code == 200, decide.text
    assert decide.json()["data"]["status"] == "approved"
