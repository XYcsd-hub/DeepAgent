"""对话请求幂等测试。

核心流程：
1. 构造幂等请求（test_chat_idempotency_returns_same_task_no）
准备载荷
构造包含 message、session_id=pytest-idem 与 idempotency_key=k-1 的对话请求载荷。

2. 重复提交请求（test_chat_idempotency_returns_same_task_no）
验证两次调用成功
携带认证头连续两次 POST /api/v1/chat/completions 发送相同载荷，断言两次状态码均为 200。

3. 校验幂等结果（test_chat_idempotency_returns_same_task_no）
断言任务号一致
断言两次返回的 data.task_no 相同，且第二次响应 data.idempotent_replay 为 True。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_chat_idempotency_returns_same_task_no(
    client: TestClient, auth_headers: dict
) -> None:
    payload = {
        "message": "查订单",
        "session_id": "pytest-idem",
        "idempotency_key": "k-1",
    }
    first = client.post(
        "/api/v1/chat/completions", headers=auth_headers, json=payload
    )
    second = client.post(
        "/api/v1/chat/completions", headers=auth_headers, json=payload
    )
    assert first.status_code == second.status_code == 200
    assert first.json()["data"]["task_no"] == second.json()["data"]["task_no"]
    assert second.json()["data"].get("idempotent_replay") is True
