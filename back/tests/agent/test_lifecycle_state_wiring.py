"""生命周期与状态管理接线测试。"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient


def test_executor_records_lifecycle() -> None:
    from app.agents.executor.executor import Executor
    from app.agents.planner.plan_schema import Plan, PlanStep
    from app.harness.lifecycle.lifecycle_manager import lifecycle_manager

    plan = Plan(
        intent="order_inquiry",
        summary="查询订单",
        steps=[PlanStep(step=1, title="查询订单", agent="order", tools=["get_order"])],
    )
    asyncio.run(
        Executor().execute(
            plan,
            "查订单 ORD20261201001",
            {"role": "admin", "session_id": "pytest-lifecycle"},
        )
    )
    record = lifecycle_manager.get("order")
    assert record is not None
    assert record["state"] in {"paused", "failed"}


def test_supervisor_updates_state_and_checkpoint(
    client: TestClient, auth_headers: dict
) -> None:
    from app.harness.state_manager.state_manager import state_manager

    response = client.post(
        "/api/v1/chat/completions",
        headers=auth_headers,
        json={"message": "查订单", "session_id": "pytest-state"},
    )
    assert response.status_code == 200, response.text
    task_no = response.json()["data"]["task_no"]
    assert task_no

    state = state_manager.get(task_no)
    assert state is not None
    assert state["data"].get("phase") in {
        "answer",
        "reflect",
        "execute",
        "plan",
        "intent",
    }
    assert state_manager.list_checkpoints(task_no)
