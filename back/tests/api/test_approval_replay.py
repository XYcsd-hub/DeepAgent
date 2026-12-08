"""审批通过后重放高风险工具测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_approved_write_tool_is_replayed(
    client: TestClient, auth_headers: dict
) -> None:
    from app.harness.permission_manager.approval_manager import approval_manager
    from app.harness.tool_manager.tool_manager import tool_manager

    result = tool_manager.execute(
        "create_ticket",
        {
            "title": "测试审批重放",
            "description": "客户反馈商品破损",
            "customer_id": 1,
        },
        role="agent",
    )
    assert result["success"] is False
    approval_no = result["data"]["approval_no"]
    assert approval_no

    response = client.post(
        f"/api/v1/permissions/approvals/{approval_no}/approve",
        headers=auth_headers,
        json={"comment": "同意"},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["approval"]["status"] == "approved"
    assert data["execution"] is not None
    # 兼容扁平字段
    assert data["status"] == "approved"

    record = approval_manager.get(approval_no)
    assert record["execution_result"] is not None
    assert record["role"] == "agent"

    # 重复审批应被拒绝，且不会再次重放
    again = client.post(
        f"/api/v1/permissions/approvals/{approval_no}/approve",
        headers=auth_headers,
        json={"comment": "再次同意"},
    )
    assert again.status_code == 400
