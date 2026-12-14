"""应用生命周期测试：启动/关闭时回收残留沙箱容器。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import app.main as main_module


def test_lifespan_reclaims_sandbox_containers(monkeypatch) -> None:
    events: list[str] = []

    monkeypatch.setattr(main_module, "setup_logging", lambda: None)
    monkeypatch.setattr(main_module, "init_db", lambda: None)
    monkeypatch.setattr(main_module, "check_database", lambda: (True, ""))
    monkeypatch.setattr(main_module, "redis_health", lambda: (True, ""))
    monkeypatch.setattr(main_module, "milvus_health", lambda: (True, ""))
    monkeypatch.setattr(main_module, "close_redis", lambda: None)
    monkeypatch.setattr(main_module, "close_milvus", lambda: None)
    monkeypatch.setattr(main_module, "dispose_engine", lambda: None)
    monkeypatch.setattr(
        main_module,
        "sandbox_manager",
        SimpleNamespace(
            cleanup_orphans=lambda: events.append("cleanup") or 2
        ),
    )

    async def run() -> None:
        async with main_module.lifespan(None):
            events.append("running")

    asyncio.run(run())

    assert events == ["cleanup", "running", "cleanup"]
