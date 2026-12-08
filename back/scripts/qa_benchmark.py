"""QA 性能基线：API 延迟、SQL 查询数、并发与 Agent 耗时。

使用测试库与 mock LLM，不触碰业务库。运行：
    .venv/Scripts/python.exe scripts/qa_benchmark.py
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
load_dotenv(BACKEND_DIR / ".env")

pg_url = os.environ.get("PG_URL")
if not pg_url:
    raise SystemExit("缺少 PG_URL")

url = make_url(pg_url)
database = url.database or ""
test_database = database if database.endswith("_test") else f"{database}_test"
test_url = url.set(database=test_database).render_as_string(hide_password=False)

os.environ.update(
    {
        "DATABASE_URL": test_url,
        "APP_ENV": "testing",
        "DEBUG": "false",
        "SECRET_KEY": "qa-benchmark-secret-key-32-bytes!!",
        "LLM_PROVIDER": "mock",
        "AUTO_INIT_DB": "false",
        "AUTO_SEED_DB": "false",
        "LOG_LEVEL": "ERROR",
        "REDIS_DATABASE": "15",
        "TEST_REDIS_DATABASE": "15",
        "KNOWLEDGE_DIR": str(BACKEND_DIR / "data" / "qa_benchmark_knowledge"),
    }
)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402

from app.database.postgres.connection import get_engine  # noqa: E402
from app.main import app  # noqa: E402

engine = get_engine()
_query_count = {"value": 0}


@event.listens_for(engine, "before_cursor_execute")
def _count_queries(*args, **kwargs):  # noqa: ANN002, ANN003
    _query_count["value"] += 1


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(pct * (len(ordered) - 1)))))
    return ordered[index]


def _measure(fn, repeats: int) -> dict:
    # 预热一次，排除首次导入/连接开销
    fn()
    samples: list[float] = []
    for _ in range(repeats):
        started = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - started) * 1000)
    return {
        "repeats": repeats,
        "mean_ms": round(statistics.mean(samples), 2),
        "p50_ms": round(_percentile(samples, 0.50), 2),
        "p95_ms": round(_percentile(samples, 0.95), 2),
        "min_ms": round(min(samples), 2),
        "max_ms": round(max(samples), 2),
    }


def _count_queries(fn) -> int:
    _query_count["value"] = 0
    fn()
    return _query_count["value"]


def main() -> None:
    client = TestClient(app, raise_server_exceptions=False)

    login = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123"}
    )
    if login.status_code != 200:
        raise SystemExit(f"管理员登录失败: {login.status_code} {login.text[:200]}")
    headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}

    orders = client.get(
        "/api/v1/orders", headers=headers, params={"page": 1, "page_size": 20}
    )
    order_id = None
    if orders.status_code == 200:
        items = (orders.json().get("data") or {}).get("items") or []
        if items:
            order_id = items[0]["id"]

    report: dict = {
        "environment": {
            "database": test_database,
            "llm_provider": os.environ.get("LLM_PROVIDER"),
            "milvus": "unavailable",
            "redis": "unavailable_or_degraded",
        },
        "api_latency": {},
        "sql_queries": {},
        "concurrency": {},
        "agent": {},
    }

    endpoints = {
        "GET /customers": lambda: client.get(
            "/api/v1/customers", headers=headers, params={"page": 1, "page_size": 20}
        ),
        "GET /orders": lambda: client.get(
            "/api/v1/orders", headers=headers, params={"page": 1, "page_size": 20}
        ),
        "GET /tickets": lambda: client.get(
            "/api/v1/tickets", headers=headers, params={"page": 1, "page_size": 20}
        ),
        "GET /monitor/overview": lambda: client.get(
            "/api/v1/monitor/overview", headers=headers
        ),
        "POST /knowledge/search": lambda: client.post(
            "/api/v1/knowledge/search",
            headers=headers,
            json={"query": "退款政策", "top_k": 5},
        ),
    }
    if order_id is not None:
        endpoints["GET /orders/{id}"] = lambda: client.get(
            f"/api/v1/orders/{order_id}", headers=headers
        )

    for name, fn in endpoints.items():
        report["api_latency"][name] = _measure(fn, 20)
        report["sql_queries"][name] = _count_queries(fn)

    # 并发：8 线程 × 5 次列表请求
    def _hit() -> int:
        response = client.get(
            "/api/v1/orders", headers=headers, params={"page": 1, "page_size": 10}
        )
        return response.status_code

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(lambda _: _hit(), range(40)))
    elapsed = time.perf_counter() - started
    report["concurrency"] = {
        "requests": len(statuses),
        "workers": 8,
        "elapsed_s": round(elapsed, 3),
        "throughput_rps": round(len(statuses) / elapsed, 2),
        "status_codes": {str(code): statuses.count(code) for code in set(statuses)},
    }

    # Agent：mock LLM 下的完整对话
    chat_payload = {
        "message": "帮我查一下订单 ORD20261201001 的状态",
        "customer_id": 1,
    }

    def _chat():
        return client.post(
            "/api/v1/chat/completions", headers=headers, json=chat_payload
        )

    report["agent"]["chat_completion"] = _measure(_chat, 5)
    chat_response = _chat()
    if chat_response.status_code == 200:
        data = chat_response.json().get("data", {})
        report["agent"]["elapsed_ms_reported"] = data.get("elapsed_ms")
        report["agent"]["intent"] = data.get("intent")
        report["agent"]["tool_calls"] = len(data.get("tool_calls") or [])
        report["agent"]["answer_chars"] = len(str(data.get("answer") or ""))
        report["agent"]["usage"] = data.get("usage")
    else:
        report["agent"]["error"] = chat_response.text[:300]

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
