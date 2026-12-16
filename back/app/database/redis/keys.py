"""
Redis Key 统一命名模块（与基础设施文档保持一致的 7 类结构）。

所有 Redis 键名集中在这里生成，避免各模块硬编码字符串导致命名冲突：
1. user_token：用户 Token 缓存键。
2. conversation：会话状态缓存键。
3. chat_window：用户会话短期记忆窗口键。
4. agent_run：Agent 运行状态键。
5. agent_task：后台任务状态键。
6. ticket_lock：工单分布式锁键。
7. knowledge_cache：知识库检索结果缓存键。

核心流程：
1. 用户与会话键（user_token / conversation / chat_window）
生成身份与会话相关键名
按 user:token:{user_id}、conversation:{session_id}、chat_window:{user_id}:{session_id} 规则拼接键，分别用于 Token、会话状态与短期记忆窗口缓存。

2. Agent 与任务键（agent_run / agent_task）
生成运行与任务状态键名
按 agent:run:{run_id} 与 agent:task:{task_id} 规则生成 Agent 运行状态和后台任务状态缓存键。

3. 锁与知识库键（ticket_lock / knowledge_cache）
生成并发控制与检索缓存键名
按 ticket:lock:{ticket_id} 与 knowledge:cache:{query_hash} 规则生成工单分布式锁键和知识库检索结果缓存键。

4. 公开接口清单（__all__）
集中声明导出函数
通过 __all__ 列出七个键名生成函数，确保全系统 Redis 键命名统一且不冲突。
"""

from __future__ import annotations


# 用户 Token 缓存键
def user_token(user_id: int | str) -> str:
    return f"user:token:{user_id}"


# 会话缓存键
def conversation(session_id: str) -> str:
    return f"conversation:{session_id}"


# 会话短期记忆窗口键
def chat_window(user_id: int | str, session_id: str) -> str:
    return f"chat_window:{user_id}:{session_id}"


# Agent 运行状态键
def agent_run(run_id: str) -> str:
    return f"agent:run:{run_id}"


# 后台任务状态键
def agent_task(task_id: str) -> str:
    return f"agent:task:{task_id}"


# 工单分布式锁键
def ticket_lock(ticket_id: int | str) -> str:
    return f"ticket:lock:{ticket_id}"


# 知识库缓存键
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
