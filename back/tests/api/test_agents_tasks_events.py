"""Agent / 任务 / 事件 / 监控 / 记忆 / 审批接口测试。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient


def test_agent_registry_crud(client: TestClient, auth_headers: dict) -> None:
    listing = client.get("/api/v1/agents", headers=auth_headers)
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] >= 7

    suffix = uuid.uuid4().hex[:8]
    created = client.post(
        "/api/v1/agents",
        headers=auth_headers,
        json={
            "name": f"测试 Agent {suffix}",
            "agent_type": "test",
            "description": "pytest",
            "tools": ["get_order"],
            "skills": ["order_investigation"],
        },
    )
    assert created.status_code == 200, created.text
    agent = created.json()["data"]
    assert agent["name"] == f"测试 Agent {suffix}"

    updated = client.put(
        f"/api/v1/agents/{agent['id']}",
        headers=auth_headers,
        json={"description": "updated", "is_enabled": False},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["description"] == "updated"
    assert updated.json()["data"]["is_enabled"] is False

    status = client.get(
        f"/api/v1/agents/{agent['id']}/status", headers=auth_headers
    )
    assert status.status_code == 200
    assert status.json()["data"]["name"] == f"测试 Agent {suffix}"

    deleted = client.delete(
        f"/api/v1/agents/{agent['id']}", headers=auth_headers
    )
    assert deleted.status_code == 200
    assert deleted.json()["data"]["deleted"] is True


def test_task_and_event_flow(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]
    created = client.post(
        "/api/v1/tasks",
        headers=auth_headers,
        json={
            "title": f"测试任务 {suffix}",
            "task_type": "chat",
            "agent_id": 1,
            "message": "测试消息",
            "auto_run": False,
        },
    )
    assert created.status_code == 200, created.text
    task = created.json()["data"]
    assert task["task_no"]
    assert task["status"] == "pending"
    assert task["agent_id"] == 1

    listing = client.get("/api/v1/tasks", headers=auth_headers)
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] >= 1

    detail = client.get(f"/api/v1/tasks/{task['id']}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["task_no"] == task["task_no"]

    events = client.get(
        f"/api/v1/tasks/{task['id']}/events", headers=auth_headers
    )
    assert events.status_code == 200
    assert events.json()["data"]["total"] >= 1

    event_list = client.get("/api/v1/events", headers=auth_headers)
    assert event_list.status_code == 200
    assert event_list.json()["data"]["total"] >= 1

    cancelled = client.post(
        f"/api/v1/tasks/{task['id']}/cancel", headers=auth_headers
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["status"] == "cancelled"


def test_monitor_endpoints(client: TestClient, auth_headers: dict) -> None:
    overview = client.get("/api/v1/monitor/overview", headers=auth_headers)
    assert overview.status_code == 200
    assert "tasks" in overview.json()["data"]

    tasks = client.get("/api/v1/monitor/tasks", headers=auth_headers)
    assert tasks.status_code == 200
    assert "stats" in tasks.json()["data"]

    events = client.get("/api/v1/monitor/events", headers=auth_headers)
    assert events.status_code == 200
    assert "items" in events.json()["data"]

    harness = client.get("/api/v1/harness/overview", headers=auth_headers)
    assert harness.status_code == 200


def test_memory_flow(client: TestClient, auth_headers: dict) -> None:
    owner_id = f"mem-{uuid.uuid4().hex[:8]}"
    remembered = client.post(
        "/api/v1/memory/remember",
        headers=auth_headers,
        json={
            "owner_type": "customer",
            "owner_id": owner_id,
            "content": "客户偏好顺丰快递，讨厌延误",
            "scope": "long_term",
        },
    )
    assert remembered.status_code == 200, remembered.text
    assert remembered.json()["data"]["embedding_id"]

    recalled = client.post(
        "/api/v1/memory/recall",
        headers=auth_headers,
        json={"query": "快递偏好", "owner_id": owner_id, "top_k": 3},
    )
    assert recalled.status_code == 200
    assert isinstance(recalled.json()["data"], list)

    listing = client.get(f"/api/v1/memory/{owner_id}", headers=auth_headers)
    assert listing.status_code == 200
    items = listing.json()["data"]
    assert len(items) >= 1
    memory_id = items[0]["id"]

    deleted = client.delete(
        f"/api/v1/memory/{memory_id}", headers=auth_headers
    )
    assert deleted.status_code == 200, deleted.text


def test_approval_flow(client: TestClient, auth_headers: dict) -> None:
    from app.harness.permission_manager.approval_manager import approval_manager

    approval = approval_manager.request(
        "create_refund",
        {"order_no": "ORD-APPROVAL-FLOW"},
        reason="测试审批",
        risk_level="high",
    )
    listing = client.get("/api/v1/permissions/approvals", headers=auth_headers)
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] >= 1

    approved = client.post(
        f"/api/v1/permissions/approvals/{approval['approval_no']}/approve",
        headers=auth_headers,
        json={"comment": "ok"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["status"] == "approved"
