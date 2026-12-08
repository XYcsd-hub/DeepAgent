"""权限统一测试：数据库 RBAC 变更即时影响工具执行。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_db_role_permission_change_affects_tool_execution(
    client: TestClient, auth_headers: dict
) -> None:
    from app.harness.tool_manager.tool_manager import tool_manager

    original = client.get(
        "/api/v1/permissions/roles/customer/permissions", headers=auth_headers
    )
    assert original.status_code == 200, original.text
    original_codes = original.json()["data"]["permissions"]

    try:
        denied = tool_manager.execute(
            "cancel_order",
            {"order_no": "X", "reason": "test"},
            role="customer",
        )
        assert denied["success"] is False
        assert "没有权限" in str(denied.get("error") or "")

        update = client.put(
            "/api/v1/permissions/roles/customer/permissions",
            headers=auth_headers,
            json={"permissions": ["order:read", "order:write"]},
        )
        assert update.status_code == 200, update.text

        result = tool_manager.execute(
            "cancel_order",
            {"order_no": "X", "reason": "test"},
            role="customer",
        )
        assert "没有权限" not in str(result.get("error") or "")
    finally:
        client.put(
            "/api/v1/permissions/roles/customer/permissions",
            headers=auth_headers,
            json={"permissions": original_codes},
        )
