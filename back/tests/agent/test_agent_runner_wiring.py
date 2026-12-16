"""AgentRunner 主链路接线测试：run 记录、事件落库与 context 透传。

核心流程：
1. 发起对话请求（test_chat_creates_agent_run_and_events）
调用对话接口
携带认证头向 /api/v1/chat/completions 发送“帮我查订单”和 session_id=pytest-wiring，断言 HTTP 200 并取得 task_no。

2. 校验运行与事件落库（test_chat_creates_agent_run_and_events）
检查数据库记录
在 session_scope 中按 run_id 查询 AgentRun，断言状态为 succeeded/failed 且 agent_name 为 supervisor，并统计同一 run_id 的 AgentEvent 数量大于 0。

3. 直接调用运行器（test_agent_runner_accepts_context）
验证 context 透传
通过 asyncio.run 调用 agent_runner.run，传入订单查询、session_id、task_no=TASK-PYTEST 与 role/actor 上下文，断言返回 task_no 一致且结果包含 answer。"""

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
