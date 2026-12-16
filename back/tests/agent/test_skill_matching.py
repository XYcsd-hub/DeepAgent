"""技能匹配与消费测试。

核心流程：
1. 技能匹配注册表（test_skill_registry_matches_order_investigation）
验证关键词匹配技能
调用 skill_manager.match("帮我查订单 ORD20261201001")，断言返回非空匹配，包含 order_investigation，且首项 score 大于 0。

2. 技能匹配接口（test_skill_match_api）
验证 /skills/match
携带认证头 GET /api/v1/skills/match?q=退款怎么处理，断言 200 且 items 非空、首项名称为 refund_processing。

3. 规划器注入技能（test_planner_injects_matched_skill）
验证上下文技能写入
构造含 intent=order_inquiry 的 context，通过 asyncio.run 调用 planner.plan(..., use_llm=False)，断言 context 写入 skill 且名称为 order_investigation。"""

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
