"""记忆写入与检索接线测试。

核心流程：
1. 写入长期记忆（test_keyword_search_uses_local_memory）
保存客户偏好
调用 memory_manager.remember 以 customer/1 写入“客户偏好顺丰快递”并指定 scope=profile。

2. 关键词检索验证（test_keyword_search_uses_local_memory）
验证 local memory 检索
通过 memory_manager.retriever.keyword_search 搜索“顺丰”，断言结果非空、首条内容含“顺丰”且 score 大于 0。

3. 对话触发摘要记忆（test_chat_writes_summary_memory）
验证对话记忆写入
携带认证头向 /api/v1/chat/completions 发送查订单消息与 session_id=pytest-mem，断言 200 且 summary 或 short_term 中存在该会话记忆。

4. 校验记忆快照（test_chat_writes_summary_memory）
验证快照结构
调用 memory_manager.snapshot()，断言 short_term 非空且返回字典包含 stats 字段。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_keyword_search_uses_local_memory() -> None:
    from app.harness.memory_manager.memory_manager import memory_manager

    memory_manager.remember("customer", "1", "客户偏好顺丰快递", scope="profile")
    results = memory_manager.retriever.keyword_search(
        "顺丰", owner_id="1", limit=5
    )
    assert results
    assert "顺丰" in results[0]["content"]
    assert results[0]["score"] > 0


def test_chat_writes_summary_memory(
    client: TestClient, auth_headers: dict
) -> None:
    from app.harness.memory_manager.memory_manager import memory_manager

    response = client.post(
        "/api/v1/chat/completions",
        headers=auth_headers,
        json={"message": "查订单 ORD20261201001", "session_id": "pytest-mem"},
    )
    assert response.status_code == 200, response.text
    assert memory_manager.summary.get("pytest-mem") or memory_manager.get_short_term(
        "pytest-mem"
    )
    snapshot = memory_manager.snapshot()
    assert snapshot["short_term"]
    assert "stats" in snapshot
