"""Redis Key 统一命名（与基础设施文档保持一致的 7 类结构）。"""

from __future__ import annotations


def user_token(user_id: int | str) -> str:
    return f"user:token:{user_id}"


def conversation(session_id: str) -> str:
    return f"conversation:{session_id}"


def chat_window(user_id: int | str, session_id: str) -> str:
    return f"chat_window:{user_id}:{session_id}"


def agent_run(run_id: str) -> str:
    return f"agent:run:{run_id}"


def agent_task(task_id: str) -> str:
    return f"agent:task:{task_id}"


def ticket_lock(ticket_id: int | str) -> str:
    return f"ticket:lock:{ticket_id}"


def knowledge_cache(query_hash: str) -> str:
    return f"knowledge:cache:{query_hash}"


__all__ = [
    "user_token",
    "conversation",
    "chat_window",
    "agent_run",
    "agent_task",
    "ticket_lock",
    "knowledge_cache",
]
