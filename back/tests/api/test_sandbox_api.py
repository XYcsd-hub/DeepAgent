"""沙箱管理接口测试。

核心流程：
1. 沙箱状态与配置（test_sandbox_status / test_sandbox_config）
验证配置与镜像信息
携带认证头 GET /api/v1/sandbox/status 断言 enabled、docker.available、镜像名 python:3.12.16-bookworm、max_concurrency=2 与工作区镜像；GET /api/v1/sandbox/config 断言超时与网络等配置。

2. 执行记录分页（test_sandbox_executions）
验证执行列表结构
携带认证头 GET /api/v1/sandbox/executions，断言 200 且 data 含 items、page=1、page_size=20。

3. 访问权限控制（test_sandbox_requires_staff）
验证仅员工可用
使用 customer_headers 访问 /api/v1/sandbox/status，断言返回 403。

4. 工具列表与元数据（test_python_execute_visible_in_tool_list / test_workspace_tools_visible_in_tool_list / test_python_execute_metadata）
验证沙箱工具暴露
查询 /api/v1/tools 断言包含 python_execute 以及四个工作区工具，查询 /api/v1/tools/python_execute 断言 permission=sandbox:execute、risk_level=critical、requires_approval=True。"""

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
