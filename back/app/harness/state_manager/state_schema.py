"""Agent 状态结构定义。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_state(
    agent_id: str,
    session_id: str | None = None,
    initial: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """创建一份新的 Agent 状态快照。"""
    timestamp = now_iso()
    return {
        "agent_id": agent_id,
        "session_id": session_id,
        "status": "created",
        "step": 0,
        "data": dict(initial or {}),
        "created_at": timestamp,
        "updated_at": timestamp,
        "history": [],
    }


def new_checkpoint(
    agent_id: str, state: dict[str, Any], label: str | None = None
) -> dict[str, Any]:
    """创建检查点记录。"""
    return {
        "checkpoint_id": uuid.uuid4().hex,
        "agent_id": agent_id,
        "label": label or "auto",
        "created_at": now_iso(),
        "state": state,
    }
