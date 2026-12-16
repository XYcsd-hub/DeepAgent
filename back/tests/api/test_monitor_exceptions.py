"""异常监控与工具执行日志接口测试。

核心流程：
1. 准备认证上下文（client / auth_headers）
提供管理员会话
pytest 夹具提供 TestClient 与管理员认证头 auth_headers，用于访问监控接口。

2. 查询异常监控（test_monitor_exceptions_shape）
验证异常总览结构
携带认证头 GET /api/v1/monitor/exceptions，断言 200 且 data 包含 severity（ok/warning/critical）、items、summary 与 dependencies。

3. 查询工具执行日志（test_monitor_tool_logs）
验证日志分页结构
携带认证头 GET /api/v1/monitor/tool-logs，断言 200 且 data 包含 items、page=1、page_size=20。"""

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
