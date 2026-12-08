"""Agent 运行期 24 表验证：agent_runs / agent_events / tool_execution_logs。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select

from app.database.postgres.base import Base
from app.database.postgres.connection import session_scope
from app.database.postgres.models import (
    AgentEvent,
    AgentRun,
    ToolExecutionLog,
)
from app.harness.event_manager import event_manager
from app.harness.memory_manager.memory_manager import memory_manager
from app.harness.permission_manager.approval_manager import approval_manager
from app.harness.tool_manager.tool_manager import tool_manager
from app.schemas.task import TaskCreate
from app.services import monitor_service, task_service


def _create_task(title: str, message: str):
    with session_scope() as session:
        return task_service.create_task(
            session,
            TaskCreate(
                title=title,
                agent_id=1,
                message=message,
                auto_run=False,
            ),
        )


def test_task_uses_agent_runs() -> None:
    suffix = uuid.uuid4().hex[:8]
    task = _create_task(f"运行期任务 {suffix}", "测试消息")
    assert task.task_no
    with session_scope() as session:
        run = session.execute(
            select(AgentRun).where(AgentRun.run_id == task.task_no)
        ).scalar_one()
        assert run.agent_name == "supervisor"
        assert (run.input_data or {}).get("agent_id") == 1
        assert (run.input_data or {}).get("title") == f"运行期任务 {suffix}"


def test_events_use_agent_events() -> None:
    suffix = uuid.uuid4().hex[:8]
    task = _create_task(f"事件任务 {suffix}", "事件测试")
    event_manager.publish(
        "task.started",
        {"task_no": task.task_no, "step": "test"},
        source="pytest",
        correlation_id=task.task_no,
    )
    with session_scope() as session:
        count = session.execute(
            select(func.count(AgentEvent.id)).where(
                AgentEvent.run_id == task.task_no
            )
        ).scalar_one()
        assert count >= 1
        items, total = monitor_service.list_events_from_db(
            session, correlation_id=task.task_no
        )
        assert total >= 1
        assert any(item["type"] == "task.started" for item in items)


def test_tool_execution_logs() -> None:
    suffix = uuid.uuid4().hex[:8]
    task = _create_task(f"工具任务 {suffix}", "工具测试")
    result = tool_manager.execute(
        "get_order",
        {"order_no": f"NONEXISTENT-{suffix}"},
        role="admin",
        run_id=task.task_no,
    )
    assert result["tool"] == "get_order"
    with session_scope() as session:
        count = session.execute(
            select(func.count(ToolExecutionLog.id)).where(
                ToolExecutionLog.run_id == task.task_no
            )
        ).scalar_one()
        assert count >= 1


def test_memory_and_approval_do_not_use_legacy_tables() -> None:
    assert "memories" not in Base.metadata.tables
    assert "approvals" not in Base.metadata.tables

    owner_id = f"owner-{uuid.uuid4().hex[:8]}"
    memory_manager.remember(
        "customer", owner_id, "客户喜欢顺丰快递", scope="long_term"
    )
    items = memory_manager.list_memories(owner_id=owner_id)
    assert len(items) >= 1
    assert memory_manager.delete(items[0]["id"]) is True

    approval = approval_manager.request(
        "create_refund", {"order_no": "X"}, reason="pytest"
    )
    decided = approval_manager.decide(
        approval["approval_no"], True, decided_by="pytest", comment="ok"
    )
    assert decided["status"] == "approved"
