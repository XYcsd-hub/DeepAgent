"""
Redis 数据访问层。

统一导出 Redis 连接、缓存仓库与任务协调仓库：
1. 连接管理：get_redis / redis_health / close_redis。
2. 缓存仓库：CacheRepository 与全局实例 cache_repository，支持字符串、JSON、
   Hash、List、Set、分布式锁，并在 Redis 不可用时降级到进程内缓存。
3. 任务仓库：TaskRepository 与全局实例 task_repository，保存任务状态与取消标记。

核心流程：
1. 连接管理导出（get_redis / redis_health / close_redis）
统一暴露 Redis 连接入口
从 connection 模块导出客户端获取、健康检查与连接释放函数。

2. 缓存仓库导出（CacheRepository / cache_repository）
统一暴露缓存操作入口
从 cache_repository 模块导出缓存类与全局实例，提供字符串、JSON、Hash、List、Set 与分布式锁能力。

3. 任务仓库导出（TaskRepository / task_repository）
统一暴露任务状态入口
从 task_repository 模块导出任务仓库类与全局实例，负责保存任务状态与取消标记。

4. 公开接口清单（__all__）
限定模块导出范围
通过 __all__ 声明七个对外符号，供数据访问层统一导入。
"""

from app.database.redis.cache_repository import CacheRepository, cache_repository
from app.database.redis.connection import close_redis, get_redis, redis_health
from app.database.redis.task_repository import TaskRepository, task_repository

__all__ = [
    "get_redis",
    "redis_health",
    "close_redis",
    "CacheRepository",
    "cache_repository",
    "TaskRepository",
    "task_repository",
]
