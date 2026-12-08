"""异常监控与工具执行日志接口测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_monitor_exceptions_shape(
    client: TestClient, auth_headers: dict
) -> None:
    response = client.get("/api/v1/monitor/exceptions", headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["severity"] in {"ok", "warning", "critical"}
    assert "items" in data and "summary" in data
    assert "dependencies" in data


def test_monitor_tool_logs(client: TestClient, auth_headers: dict) -> None:
    response = client.get("/api/v1/monitor/tool-logs", headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert "items" in data
    assert data["page"] == 1
    assert data["page_size"] == 20
