"""健康检查与基础接口测试。

核心流程：
1. 存活探针（test_live）
验证 /health/live
不携带认证 GET /health/live，断言 200 且 data.status 为 alive。

2. 健康状态（test_health_status）
验证 /api/v1/health
GET /api/v1/health 断言 code=0 且 data 含 status，components 名称集合包含 postgres 与 redis。

3. 就绪探针（test_ready）
验证 /api/v1/health/ready
GET /api/v1/health/ready 断言 200 且 data.status 为 ready 或 degraded。

4. 根路径与 OpenAPI（test_root / test_openapi）
验证基础文档接口
GET / 断言 200 且 data.name 非空，GET /openapi.json 断言 200 且 info.title 非空。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_live(client: TestClient) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "alive"


def test_health_status(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["code"] == 0
    assert "status" in payload["data"]
    names = {component["name"] for component in payload["data"]["components"]}
    assert {"postgres", "redis"} <= names


def test_ready(client: TestClient) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json()["data"]["status"] in {"ready", "degraded"}


def test_root(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["data"]["name"]


def test_openapi(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert response.json()["info"]["title"]
