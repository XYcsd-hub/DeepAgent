"""Agent 配置持久化与按类型运行测试。

核心流程：
1. 更新 Agent 配置（test_agent_config_survives_reload）
修改并准备回滚
携带认证头获取 Agent 列表取首个 id，读取原始配置后 PUT /api/v1/agents/{id} 将 description 改为“持久化测试”，断言 200。

2. 模拟重载读取配置（test_agent_config_survives_reload）
验证配置持久化
清空 agent_service._registry 并调用 _seed_registry 模拟重载，再 GET 该 Agent 断言 description 为“持久化测试”，finally 中恢复原始描述。

3. 设置订单 Agent 配置（test_run_agent_uses_selected_agent_type）
准备按类型运行
找到 agent_type=order 的 Agent，保存原始配置并通过 PUT 设置 system_prompt、tools=[get_order]、skills=[order_investigation]，断言 200。

4. 按类型执行并校验记录（test_run_agent_uses_selected_agent_type）
验证 AgentRun 归属
POST /api/v1/agents/{id}/run 发送查订单消息，断言 200、run_id 以 TASK 开头，并在数据库查询 AgentRun 断言 agent_name 为 order，finally 恢复原始配置。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_agent_config_survives_reload(
    client: TestClient, auth_headers: dict
) -> None:
    from app.services import agent_service

    agents = client.get("/api/v1/agents", headers=auth_headers).json()["data"]["items"]
    agent_id = agents[0]["id"]
    original = client.get(
        f"/api/v1/agents/{agent_id}", headers=auth_headers
    ).json()["data"]

    try:
        update = client.put(
            f"/api/v1/agents/{agent_id}",
            headers=auth_headers,
            json={"description": "持久化测试"},
        )
        assert update.status_code == 200, update.text

        agent_service._registry.clear()
        agent_service._seed_registry()
        loaded = client.get(
            f"/api/v1/agents/{agent_id}", headers=auth_headers
        ).json()["data"]
        assert loaded["description"] == "持久化测试"
    finally:
        client.put(
            f"/api/v1/agents/{agent_id}",
            headers=auth_headers,
            json={"description": original.get("description")},
        )


def test_run_agent_uses_selected_agent_type(
    client: TestClient, auth_headers: dict
) -> None:
    from app.database.postgres.connection import session_scope
    from app.database.postgres.models import AgentRun

    agents = client.get("/api/v1/agents", headers=auth_headers).json()["data"]["items"]
    order_agent = next(
        (item for item in agents if item.get("agent_type") == "order"), None
    )
    assert order_agent is not None
    agent_id = order_agent["id"]
    original = client.get(
        f"/api/v1/agents/{agent_id}", headers=auth_headers
    ).json()["data"]

    try:
        update = client.put(
            f"/api/v1/agents/{agent_id}",
            headers=auth_headers,
            json={
                "system_prompt": "你是订单调查 Agent，只允许查询订单。",
                "tools": ["get_order"],
                "skills": ["order_investigation"],
            },
        )
        assert update.status_code == 200, update.text

        response = client.post(
            f"/api/v1/agents/{agent_id}/run",
            headers=auth_headers,
            json={"message": "查订单 ORD20261201001"},
        )
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        run_id = data["run_id"]
        assert run_id.startswith("TASK")
        with session_scope() as session:
            run = session.query(AgentRun).filter_by(run_id=run_id).one()
            assert run.agent_name == "order"
    finally:
        client.put(
            f"/api/v1/agents/{agent_id}",
            headers=auth_headers,
            json={
                "system_prompt": original.get("system_prompt") or "",
                "tools": original.get("tools"),
                "skills": original.get("skills"),
            },
        )
