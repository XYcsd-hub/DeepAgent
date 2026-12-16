"""Agent 状态结构定义。

提供状态与检查点的数据结构构造函数及时间工具：
1. now_iso：生成当前 UTC 时间的 ISO 字符串。
2. new_state：创建包含默认字段的 Agent 初始状态快照。
3. new_checkpoint：创建带唯一 ID 的检查点记录。

核心流程：
1. 生成时间戳（now_iso）
获取当前 UTC 时间
返回 datetime.now(timezone.utc).isoformat() 的 ISO 字符串，供状态与检查点记录使用。

2. 创建状态快照（new_state）
构造 Agent 初始状态
生成包含 agent_id、session_id、默认 status=created、step=0、data、时间戳与空 history 的状态字典。

3. 创建检查点记录（new_checkpoint）
包装状态为检查点
使用 uuid4 十六进制作为 checkpoint_id，label 缺省为 auto，记录 agent_id、创建时间与传入状态。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any


# 获取当前 UTC 时间的 ISO 字符串
def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# 创建一份新的 Agent 状态快照（含默认状态、步数与空历史）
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


# 创建检查点记录（生成唯一 ID，标签缺省为 auto）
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
