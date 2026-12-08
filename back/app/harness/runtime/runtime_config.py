"""运行参数配置：并发度、任务超时与记忆/RAG 开关。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.config import settings


@dataclass
class RuntimeConfig:
    """Agent 运行时参数。"""

    max_concurrency: int = settings.max_concurrent_tasks
    task_timeout: int = settings.task_timeout_seconds
    enable_memory: bool = True
    enable_rag: bool = True

    @classmethod
    def from_settings(cls) -> "RuntimeConfig":
        """从全局配置构建运行参数。"""
        return cls(
            max_concurrency=max(1, int(getattr(settings, "max_concurrent_tasks", 5) or 5)),
            task_timeout=max(1, int(getattr(settings, "task_timeout_seconds", 300) or 300)),
            enable_memory=True,
            enable_rag=True,
        )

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


def get_runtime_config() -> RuntimeConfig:
    """返回当前运行参数实例。"""
    return runtime_config
