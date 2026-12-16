"""End-to-end Agent 对话链路测试（mock LLM，无需外部服务）。

核心流程：
1. 非流式对话补全（test_chat_completion）
验证同步接口返回
携带认证头 POST /api/v1/chat/completions，发送订单与物流咨询，断言状态码 200 且 data 中包含 answer 与 intent。

2. SSE 流式对话（test_chat_stream_sse）
验证流式事件序列
使用 client.stream 请求 /api/v1/chat/stream，断言 content-type 为 text/event-stream，解析 data: 行的事件列表，断言存在 done 事件且其 data 含 answer。

3. Supervisor 事件流（test_supervisor_stream_events）
验证 Supervisor 事件类型
获取 get_supervisor_agent，异步消费 agent.stream 的退款请求，断言事件类型包含 thinking 与 plan，且最后一个事件为 done。

4. Harness 与工具能力接口（test_harness_endpoints / test_tools_endpoint / test_skill_list）
验证平台能力查询
依次访问 harness 的 overview/runtime/lifecycle/tools/skills/events/state 断言 200，查询 /api/v1/tools 断言工具数至少 19，查询 /api/v1/skills 断言技能数至少 5。

5. 知识入库检索与列表信封（test_knowledge_flow / test_list_endpoints_envelope）
验证知识流程与统一响应
POST 文本知识文档后调用知识搜索断言 200，再遍历 agents/tasks/events/conversations/orders/tickets 列表，断言 code=0 且 data 含 items。"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient


def test_chat_completion(client: TestClient, auth_headers: dict) -> None:
    response = client.post(
        "/api/v1/chat/completions",
        headers=auth_headers,
        json={
            "message": "帮我查一下订单 ORD20261201001 的物流到哪了",
            "session_id": "pytest-chat-1",
            "customer_id": 1,
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data.get("answer")
    assert data.get("intent")


def test_chat_stream_sse(client: TestClient, auth_headers: dict) -> None:
    payload = {
        "message": "订单 ORD20261202002 物流三天没更新，帮我处理一下",
        "session_id": "pytest-chat-stream",
        "customer_id": 2,
    }
    chunks: list[str] = []
    with client.stream(
        "POST", "/api/v1/chat/stream", headers=auth_headers, json=payload
    ) as response:
        assert response.status_code == 200, response.read()
        assert "text/event-stream" in response.headers.get("content-type", "")
        for line in response.iter_lines():
            if line.startswith("data:"):
                chunks.append(line[5:].strip())

    assert chunks, "SSE 未返回任何数据"
    events = []
    for chunk in chunks:
        try:
            events.append(json.loads(chunk))
        except json.JSONDecodeError:
            continue
    types = [event.get("type") for event in events]
    assert "done" in types, types
    done = events[types.index("done")]
    assert done["data"].get("answer")


@pytest.mark.asyncio
async def test_supervisor_stream_events() -> None:
    from app.agents.supervisor.supervisor_agent import get_supervisor_agent

    agent = get_supervisor_agent()
    types: list[str] = []
    async for event in agent.stream(
        "我要申请退款，订单号 ORD20261203003", session_id="pytest-supervisor"
    ):
        types.append(event["type"])
    assert "thinking" in types
    assert "plan" in types
    assert types[-1] == "done"


def test_harness_endpoints(client: TestClient, auth_headers: dict) -> None:
    for path in (
        "/api/v1/harness/overview",
        "/api/v1/harness/runtime",
        "/api/v1/harness/lifecycle",
        "/api/v1/harness/tools",
        "/api/v1/harness/skills",
        "/api/v1/harness/events",
        "/api/v1/harness/state",
    ):
        response = client.get(path, headers=auth_headers)
        assert response.status_code == 200, f"{path}: {response.text}"


def test_tools_endpoint(client: TestClient, auth_headers: dict) -> None:
    response = client.get("/api/v1/tools", headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()["data"]
    items = body["items"] if isinstance(body, dict) and "items" in body else body
    assert len(items) >= 19


def test_skill_list(client: TestClient, auth_headers: dict) -> None:
    response = client.get("/api/v1/skills", headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()["data"]
    items = body.get("items") if isinstance(body, dict) else body
    assert items and len(items) >= 5


def test_knowledge_flow(client: TestClient, auth_headers: dict) -> None:
    ingest = client.post(
        "/api/v1/knowledge/documents/text",
        headers=auth_headers,
        json={
            "title": "pytest 知识",
            "content": "pytest 退货政策：签收后 7 天内可以无理由退货，质量问题 15 天内换货。",
            "metadata": {"source": "pytest"},
        },
    )
    assert ingest.status_code == 200, ingest.text
    search = client.post(
        "/api/v1/knowledge/search",
        headers=auth_headers,
        json={"query": "退货政策", "top_k": 3},
    )
    assert search.status_code == 200, search.text


def test_list_endpoints_envelope(client: TestClient, auth_headers: dict) -> None:
    """所有分页列表必须遵守 {code, message, data:{items,...}} 信封。"""
    for path in (
        "/api/v1/agents",
        "/api/v1/tasks",
        "/api/v1/events",
        "/api/v1/chat/conversations",
        "/api/v1/orders",
        "/api/v1/tickets",
    ):
        response = client.get(path, headers=auth_headers)
        assert response.status_code == 200, f"{path}: {response.text}"
        body = response.json()
        assert body.get("code") == 0, f"{path}: {body}"
        assert "items" in body.get("data", {}), f"{path}: {body}"
