"""Harness 核心组件测试：工具/事件/状态/记忆。"""

from __future__ import annotations

import pytest


def test_tool_registry_loaded() -> None:
    import app.tools  # noqa: F401

    from app.harness.tool_manager.tool_manager import tool_manager

    tools = tool_manager.list_tools("admin")
    assert len(tools) >= 19
    names = {item["name"] for item in tools}
    assert {"get_order", "get_tracking_info", "create_ticket"} <= names


def test_tool_permission_denied_for_customer() -> None:
    """customer 角色不能通过工具执行写操作。"""
    from app.harness.tool_manager.tool_manager import tool_manager

    result = tool_manager.execute(
        "cancel_order",
        {"order_no": "ORD20261201001", "reason": "越权测试"},
        role="customer",
    )
    assert result["success"] is False
    assert "没有权限" in str(result.get("error") or "")


def test_tool_execute() -> None:
    from app.harness.tool_manager.tool_manager import tool_manager

    result = tool_manager.execute("get_order", {"order_no": "ORD20261201001"}, role="admin")
    assert result["success"] is True, result
    assert result["data"]


def test_tool_unknown() -> None:
    from app.harness.tool_manager.tool_manager import tool_manager

    result = tool_manager.execute("not_exists", {}, role="admin")
    assert result["success"] is False


def test_event_bus_publish_and_history() -> None:
    from app.harness.event_manager.event_bus import event_bus

    event = event_bus.publish(
        "test.event", {"hello": "world"}, source="pytest", correlation_id="pytest-corr"
    )
    assert event["type"] == "test.event"
    history = event_bus.history(20, correlation_id="pytest-corr")
    assert history and history[-1]["payload"]["hello"] == "world"


def test_state_and_checkpoint() -> None:
    from app.harness.state_manager.state_manager import state_manager

    state = state_manager.create("pytest-agent", "pytest-session", {"step": 1})
    assert state["agent_id"] == "pytest-agent"
    state_manager.update("pytest-agent", step=2)
    checkpoint = state_manager.save_checkpoint("pytest-agent", "test")
    assert checkpoint["checkpoint_id"]
    restored = state_manager.restore(checkpoint["checkpoint_id"])
    assert restored is not None


@pytest.mark.asyncio
async def test_short_term_memory() -> None:
    from app.harness.memory_manager.memory_manager import memory_manager

    memory_manager.add_message("pytest-session", "user", "你好")
    memory_manager.add_message("pytest-session", "assistant", "您好，很高兴为您服务")
    messages = memory_manager.get_short_term("pytest-session")
    assert len(messages) >= 2
    context = memory_manager.build_context("pytest-session", "查询订单")
    assert "short_term" in context
