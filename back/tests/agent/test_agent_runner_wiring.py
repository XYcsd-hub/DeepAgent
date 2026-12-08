"""AgentRunner 主链路接线测试：run 记录、事件落库与 context 透传。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_chat_creates_agent_run_and_events(
    client: TestClient, auth_headers: dict
) -> None:
    from app.database.postgres.connection import session_scope
    from app.database.postgres.models import AgentEvent, AgentRun

    response = client.post(
        "/api/v1/chat/completions",
        headers=auth_headers,
        json={"message": "帮我查订单", "session_id": "pytest-wiring"},
    )
    assert response.status_code == 200, response.text
    task_no = response.json()["data"]["task_no"]
    assert task_no
    with session_scope() as session:
        run = session.query(AgentRun).filter_by(run_id=task_no).one()
        assert run.status in {"succeeded", "failed"}
        assert run.agent_name == "supervisor"
        events = session.query(AgentEvent).filter_by(run_id=task_no).count()
        assert events > 0


def test_agent_runner_accepts_context() -> None:
    import asyncio

    from app.harness.runtime.agent_runner import agent_runner

    result = asyncio.run(
        agent_runner.run(
            "查订单 ORD20261201001",
            session_id="pytest-runner",
            customer_id=None,
            task_no="TASK-PYTEST",
            context={"role": "admin", "actor": 1},
        )
    )
    assert result["task_no"] == "TASK-PYTEST"
    assert "answer" in result
