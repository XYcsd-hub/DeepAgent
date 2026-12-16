"""Harness 核心组件测试：工具/事件/状态/记忆。

核心流程：
1. 工具注册表加载（test_tool_registry_loaded）
验证内置工具注册
导入 app.tools 后通过 tool_manager.list_tools("admin") 获取工具列表，断言数量至少 19 且包含 get_order、get_tracking_info、create_ticket。

2. 工具权限与执行（test_tool_permission_denied_for_customer / test_tool_execute / test_tool_unknown）
校验工具执行权限与错误处理
以 customer 角色执行 cancel_order 断言权限拒绝，以 admin 执行 get_order 断言成功返回数据，再执行不存在的工具断言 success 为 False。

3. 事件总线发布（test_event_bus_publish_and_history）
验证事件记录
通过 event_bus.publish 发布 test.event 并指定 correlation_id，断言返回事件类型正确，再按 correlation_id 查询历史断言包含该载荷。

4. 状态与检查点（test_state_and_checkpoint）
验证状态保存与恢复
通过 state_manager.create 创建状态，update 修改步骤后 save_checkpoint，断言 checkpoint_id 存在且 restore 能恢复该检查点。

5. 短期记忆（test_short_term_memory）
验证消息记忆与上下文构建
向 memory_manager 添加 user/assistant 消息，断言 get_short_term 返回至少两条，并断言 build_context 结果包含 short_term。"""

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
