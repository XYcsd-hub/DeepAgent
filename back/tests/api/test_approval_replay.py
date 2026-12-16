"""审批通过后重放高风险工具测试。

核心流程：
1. 触发高风险工具审批（test_approved_write_tool_is_replayed）
创建待审批记录
以 agent 角色调用 tool_manager.execute("create_ticket", ...)，断言 success 为 False 并取得 data.approval_no。

2. 通过审批接口批准（test_approved_write_tool_is_replayed）
验证审批响应
携带认证头 POST /api/v1/permissions/approvals/{approval_no}/approve，提交 comment=同意，断言 200、approval.status 与 status 均为 approved 且 execution 非空。

3. 校验重放结果与重复审批（test_approved_write_tool_is_replayed）
验证记录与幂等拒绝
查询 approval_manager.get(approval_no) 断言 execution_result 非空且 role=agent，再次调用 approve 断言返回 400 防止重复重放。"""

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
