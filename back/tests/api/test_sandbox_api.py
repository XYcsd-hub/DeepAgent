"""沙箱管理接口测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_sandbox_status(client: TestClient, auth_headers: dict) -> None:
    response = client.get("/api/v1/sandbox/status", headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["enabled"] is True
    assert "available" in data["docker"]
    assert data["image"]["name"] == "python:3.12.16-bookworm"
    assert "present" in data["image"]
    assert data["max_concurrency"] == 2
    assert "stats" in data
    assert data["workspace"]["enabled"] is True
    assert data["workspace"]["image"] == "harness-sandbox:p1"


def test_sandbox_config(client: TestClient, auth_headers: dict) -> None:
    response = client.get("/api/v1/sandbox/config", headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["enabled"] is True
    assert data["timeout_seconds"] == 10
    assert data["max_timeout_seconds"] == 30
    assert data["network_enabled"] is False
    assert data["workspace"]["image"] == "harness-sandbox:p1"
    assert data["workspace"]["max_bytes"] == 104857600


def test_sandbox_executions(client: TestClient, auth_headers: dict) -> None:
    response = client.get("/api/v1/sandbox/executions", headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert "items" in data
    assert data["page"] == 1
    assert data["page_size"] == 20


def test_sandbox_requires_staff(
    client: TestClient, customer_headers: dict
) -> None:
    response = client.get("/api/v1/sandbox/status", headers=customer_headers)
    assert response.status_code == 403, response.text


def test_python_execute_visible_in_tool_list(
    client: TestClient, auth_headers: dict
) -> None:
    response = client.get("/api/v1/tools", headers=auth_headers)
    assert response.status_code == 200, response.text
    names = {item["name"] for item in response.json()["data"]["items"]}
    assert "python_execute" in names


def test_workspace_tools_visible_in_tool_list(
    client: TestClient, auth_headers: dict
) -> None:
    response = client.get("/api/v1/tools", headers=auth_headers)
    assert response.status_code == 200, response.text
    names = {item["name"] for item in response.json()["data"]["items"]}
    assert {
        "python_workspace_exec",
        "sandbox_file_write",
        "sandbox_file_read",
        "sandbox_file_list",
    } <= names


def test_python_execute_metadata(
    client: TestClient, auth_headers: dict
) -> None:
    response = client.get("/api/v1/tools/python_execute", headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["permission"] == "sandbox:execute"
    assert data["risk_level"] == "critical"
    assert data["requires_approval"] is True
