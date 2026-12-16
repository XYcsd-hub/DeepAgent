"""权限统一测试：数据库 RBAC 变更即时影响工具执行。

核心流程：
1. 读取原始权限（test_db_role_permission_change_affects_tool_execution）
记录 customer 角色权限
携带认证头 GET /api/v1/permissions/roles/customer/permissions，断言 200 并保存原权限列表用于 finally 回滚。

2. 验证默认拒绝（test_db_role_permission_change_affects_tool_execution）
确认写工具被拒
以 customer 角色调用 tool_manager.execute("cancel_order", ...)，断言 success 为 False 且错误信息包含“没有权限”。

3. 修改数据库权限（test_db_role_permission_change_affects_tool_execution）
更新角色权限
携带认证头 PUT 同一角色权限接口，将 permissions 设为 order:read 与 order:write，断言返回 200。

4. 验证权限即时生效并回滚（test_db_role_permission_change_affects_tool_execution）
断言执行结果变化并还原
再次以 customer 角色执行 cancel_order 断言错误不再包含“没有权限”，并在 finally 中把原始权限写回。"""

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
