"""agent_runs 运行记录的创建/更新，chat/task/agent 共用。

核心业务流程：
1. make_run_id：生成全局唯一的运行 ID（TASK + 时间戳 + 随机后缀）。
2. create_run：写入 running 状态的运行记录。
3. finish_run：根据是否出现错误，回写 succeeded/failed 终态与结果。

核心流程：
1. 生成运行 ID（make_run_id）
构造唯一标识
按 TASK + UTC 时间戳（yyyyMMddHHmmss）+ 8 位大写十六进制随机后缀生成全局唯一 run_id。

2. 创建运行记录（create_run）
登记开始状态
通过 session_scope 写入 AgentRun，记录会话、用户、Agent 名称、任务类型与截断后的用户消息，状态置为 running。

3. 回写运行终态（finish_run）
保存执行结果
按 run_id 查询 AgentRun，依据 error 是否存在写入 failed 或 succeeded，并保存 output_data、error_message 与完成时间。
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database.postgres.connection import session_scope
from app.database.postgres.models import AgentRun

logger = logging.getLogger(__name__)


# 生成运行 ID：TASK + 时间戳 + 8 位大写十六进制
def make_run_id() -> str:
    """生成运行 ID：TASK + yyyyMMddHHmmss + 8 位大写十六进制。"""
    return f"TASK{datetime.now(timezone.utc):%Y%m%d%H%M%S}{uuid.uuid4().hex[:8].upper()}"


# 创建一条 running 状态的运行记录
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
                    # 未显式传入 input_data 时，保存截断后的用户消息
                    input_data=input_data or {"message": message[:2000]},
                    status="running",
                    started_at=datetime.now(timezone.utc),
                )
            )
    except Exception as exc:  # pragma: no cover - 依赖数据库环境
        logger.warning("创建 AgentRun 失败（继续执行）: %s", exc)


# 回写运行终态（成功或失败）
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
            # 有 error 记为 failed，否则记为 succeeded
            run.status = "failed" if error else "succeeded"
            run.output_data = result
            run.error_message = error
            run.finished_at = datetime.now(timezone.utc)
    except Exception as exc:  # pragma: no cover - 依赖数据库环境
        logger.warning("更新 AgentRun 状态失败（已忽略）: %s", exc)


__all__ = ["make_run_id", "create_run", "finish_run"]
