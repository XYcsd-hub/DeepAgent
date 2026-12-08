"""技能匹配与消费测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_skill_registry_matches_order_investigation() -> None:
    from app.harness.skill_manager.skill_manager import skill_manager

    matches = skill_manager.match("帮我查订单 ORD20261201001")
    assert matches
    assert any(item["name"] == "order_investigation" for item in matches)
    assert matches[0]["score"] > 0


def test_skill_match_api(client: TestClient, auth_headers: dict) -> None:
    response = client.get(
        "/api/v1/skills/match", params={"q": "退款怎么处理"}, headers=auth_headers
    )
    assert response.status_code == 200, response.text
    items = response.json()["data"]["items"]
    assert items
    assert items[0]["name"] == "refund_processing"


def test_planner_injects_matched_skill() -> None:
    import asyncio

    from app.agents.planner.planner import planner

    context: dict = {"intent": "order_inquiry"}
    asyncio.run(planner.plan("请帮我查订单状态", context, use_llm=False))
    assert context.get("skill")
    assert context["skill"]["name"] == "order_investigation"
