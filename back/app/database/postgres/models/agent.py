"""Agent 运行、事件与工具执行日志模型。

对应 public.agent_runs / agent_events / tool_execution_logs。

本模块记录 Agent 一次任务执行的完整生命周期：
- AgentRun：一次 Agent 运行的输入输出、状态与起止时间。
- AgentEvent：运行过程中按序号产生的事件流，经 run_id 关联到 AgentRun。
- ToolExecutionLog：运行中每次工具调用的入参、结果与耗时，同样经 run_id 关联。
agent_events 与 tool_execution_logs 随所属 agent_runs 记录级联删除。

核心流程：
1. 运行记录表映射（AgentRun）
映射 public.agent_runs
记录一次 Agent 运行的 run_id、会话与用户外键、agent_name、输入输出 JSONB、状态与起止时间，并建立唯一约束和检索索引。

2. 事件流表映射（AgentEvent）
映射 public.agent_events
通过 run_id 外键（级联删除）关联 AgentRun，按 sequence_no 记录事件类型、名称与 JSONB 载荷，同一运行内事件序号唯一。

3. 工具调用日志表映射（ToolExecutionLog）
映射 public.tool_execution_logs
通过 run_id 外键（级联删除）关联 AgentRun，记录工具名称、类型、入参、结果、状态、错误信息与毫秒耗时。

4. 表约束与关联使用（__table_args__）
支撑运行轨迹查询
通过 run_id 唯一约束与各业务索引支撑会话时间线、用户、状态、事件类型和工具名检索，事件与工具日志随所属运行级联删除。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.postgres.base import Base


# Agent 运行记录表模型
class AgentRun(Base):
    __tablename__ = "agent_runs"
    __table_args__ = (
        # run_id 唯一，作为事件与工具日志的关联键
        UniqueConstraint("run_id", name="uq_agent_runs_run_id"),
        # 按会话时间线、用户、状态检索的索引
        Index("ix_agent_runs_conversation_created", "conversation_id", "created_at"),
        Index("ix_agent_runs_user_id", "user_id"),
        Index("ix_agent_runs_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 运行实例业务标识（全局唯一）
    run_id: Mapped[str] = mapped_column(String(100), nullable=False)
    # 所属会话，会话删除时置空
    conversation_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    # 发起用户，用户删除时置空
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 执行的 Agent 名称
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False)
    # 任务类型
    task_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # 输入数据（JSONB）
    input_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # 输出数据（JSONB）
    output_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # 运行状态: running/succeeded/failed 等
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="running"
    )
    # 失败时的错误信息
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


# Agent 事件表模型
class AgentEvent(Base):
    __tablename__ = "agent_events"
    __table_args__ = (
        # 同一运行内的事件序号唯一
        UniqueConstraint("run_id", "sequence_no", name="uq_agent_events_run_sequence"),
        # 按运行实例、事件类型检索的索引
        Index("ix_agent_events_run_id", "run_id"),
        Index("ix_agent_events_event_type", "event_type"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 所属运行标识，随 AgentRun 级联删除
    run_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("agent_runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    # 事件类型（如思考、工具调用、状态变更等）
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # 事件名称
    event_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # 事件载荷数据（JSONB）
    event_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # 同一运行内的事件顺序号
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


# 工具执行日志表模型
class ToolExecutionLog(Base):
    __tablename__ = "tool_execution_logs"
    __table_args__ = (
        # 按运行实例、工具名、执行状态检索的索引
        Index("ix_tool_logs_run_id", "run_id"),
        Index("ix_tool_logs_tool_name", "tool_name"),
        Index("ix_tool_logs_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 所属运行标识，随 AgentRun 级联删除
    run_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("agent_runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    # 被调用的工具名称
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    # 工具类型
    tool_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # 调用入参（JSONB）
    input_params: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # 调用结果（JSONB）
    output_result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # 执行状态: running/succeeded/failed 等
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="running"
    )
    # 失败时的错误信息
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 执行耗时（毫秒）
    duration_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
