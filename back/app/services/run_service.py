"""agent_runs 运行记录的创建/更新，chat/task/agent 共用。"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database.postgres.connection import session_scope
from app.database.postgres.models import AgentRun

logger = logging.getLogger(__name__)


def make_run_id() -> str:
    """生成运行 ID：TASK + yyyyMMddHHmmss + 8 位大写十六进制。"""
    return f"TASK{datetime.now(timezone.utc):%Y%m%d%H%M%S}{uuid.uuid4().hex[:8].upper()}"


def create_run(
    run_id: str,
    *,
    conversation_id: int | None = None,
    user_id: int | None = None,
    agent_name: str = "supervisor",
    task_type: str = "chat",
    message: str = "",
    input_data: dict[str, Any] | None = None,
) -> None:
    """创建运行记录；数据库不可用时记录日志后继续。"""
    try:
        with session_scope() as session:
            session.add(
                AgentRun(
                    run_id=run_id,
                    conversation_id=conversation_id,
                    user_id=user_id,
                    agent_name=agent_name,
                    task_type=task_type,
                    input_data=input_data or {"message": message[:2000]},
                    status="running",
                    started_at=datetime.now(timezone.utc),
                )
            )
    except Exception as exc:  # pragma: no cover - 依赖数据库环境
        logger.warning("创建 AgentRun 失败（继续执行）: %s", exc)


def finish_run(
    run_id: str, result: dict[str, Any] | None = None, error: str | None = None
) -> None:
    """回写运行终态；记录不存在或数据库不可用时静默跳过。"""
    try:
        with session_scope() as session:
            run = (
                session.query(AgentRun)
                .filter(AgentRun.run_id == str(run_id))
                .one_or_none()
            )
            if run is None:
                return
            run.status = "failed" if error else "succeeded"
            run.output_data = result
            run.error_message = error
            run.finished_at = datetime.now(timezone.utc)
    except Exception as exc:  # pragma: no cover - 依赖数据库环境
        logger.warning("更新 AgentRun 状态失败（已忽略）: %s", exc)


__all__ = ["make_run_id", "create_run", "finish_run"]
