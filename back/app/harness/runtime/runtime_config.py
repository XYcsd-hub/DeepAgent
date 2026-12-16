"""
运行参数配置：并发度、任务超时与记忆/RAG 开关。

核心功能：
1. 定义 RuntimeConfig 数据类，保存 Agent 运行时的并发数与超时等参数。
2. 通过 from_settings() 从全局配置 settings 收敛参数，并对非法值做下限保护。
3. 提供 to_dict() 序列化与 get_runtime_config() 全局单例读取入口。

核心流程：
1. 配置定义（RuntimeConfig）
声明运行时参数
数据类字段包括 max_concurrency、task_timeout、enable_memory 与 enable_rag，默认值取自 settings。

2. 从全局配置构建（RuntimeConfig.from_settings）
收敛并保护参数
读取 max_concurrent_tasks 与 task_timeout_seconds，对非法或小于 1 的值做下限钳制，固定开启记忆与 RAG。

3. 序列化与读取（to_dict / get_runtime_config）
输出参数与获取单例
to_dict 返回四个参数组成的字典，模块加载时创建全局 runtime_config，get_runtime_config 返回该实例。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.config import settings


# Agent 运行时参数配置
@dataclass
class RuntimeConfig:
    """Agent 运行时参数。"""

    max_concurrency: int = settings.max_concurrent_tasks
    task_timeout: int = settings.task_timeout_seconds
    enable_memory: bool = True
    enable_rag: bool = True

    # ---- 从全局配置构建运行参数
    @classmethod
    def from_settings(cls) -> "RuntimeConfig":
        """从全局配置构建运行参数。"""
        return cls(
            max_concurrency=max(1, int(getattr(settings, "max_concurrent_tasks", 5) or 5)),
            task_timeout=max(1, int(getattr(settings, "task_timeout_seconds", 300) or 300)),
            enable_memory=True,
            enable_rag=True,
        )

    # ---- 序列化为字典
    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return {
            "max_concurrency": self.max_concurrency,
            "task_timeout": self.task_timeout,
            "enable_memory": self.enable_memory,
            "enable_rag": self.enable_rag,
        }


# 全局运行参数实例（可被上层按需覆盖）
runtime_config = RuntimeConfig.from_settings()


# 获取当前运行参数实例
def get_runtime_config() -> RuntimeConfig:
    """返回当前运行参数实例。"""
    return runtime_config
