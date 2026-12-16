"""应用生命周期测试：启动/关闭时回收残留沙箱容器。

核心流程：
1. 替换外部依赖（monkeypatch）
隔离启动副作用
使用 monkeypatch 将日志、数据库、Redis、Milvus 初始化与关闭函数替换为空实现，避免真实连接。

2. 注入沙箱清理桩（SimpleNamespace）
记录清理回调时机
将 main_module.sandbox_manager 替换为带 cleanup_orphans 的假对象，调用时向 events 追加 cleanup。

3. 运行生命周期（asyncio.run / lifespan）
验证启动与关闭均清理
在 lifespan 上下文内追加 running 事件，结束后断言事件序列为 cleanup、running、cleanup。
"""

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
