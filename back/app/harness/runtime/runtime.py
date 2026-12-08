"""Agent 运行时：汇总运行状态、绑定执行器并提供整体快照。

本模块只做“编排与观测”，不实现具体业务：
各子系统的调用全部包在 try/except 中，任一子系统异常都不会影响
``/harness/runtime`` 等观测接口返回。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Callable

from app.core.constants import Roles
from app.harness.runtime.runtime_config import RuntimeConfig, runtime_config
from app.harness.runtime.task_scheduler import task_scheduler

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    """当前 UTC 时间。"""
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    """时间转 ISO 字符串。"""
    return moment.astimezone(timezone.utc).isoformat()


class AgentRuntime:
    """Agent 运行环境（进程内单例）。"""

    def __init__(self, config: RuntimeConfig | None = None) -> None:
        self._lock = threading.RLock()
        self._config = config or runtime_config
        self._runner: Any | None = None
        self._status = "ready"
        self._started_at = _utcnow()

    # ------------------------------------------------------------------ 配置
    @property
    def config(self) -> RuntimeConfig:
        """当前运行参数。"""
        return self._config

    def bind_runner(self, runner: Any) -> None:
        """绑定自定义 Agent 执行器（默认使用 ``agent_runner``）。"""
        with self._lock:
            self._runner = runner
            self._status = "running"
        logger.info("已绑定 Agent 执行器: %s", type(runner).__name__)

    def get_runner(self) -> Any:
        """获取当前执行器（未绑定时返回默认 ``agent_runner``）。"""
        with self._lock:
            if self._runner is not None:
                return self._runner
        from app.harness.runtime.agent_runner import agent_runner

        return agent_runner

    def start(self) -> dict[str, Any]:
        """标记运行时启动。"""
        with self._lock:
            self._status = "running"
            self._started_at = _utcnow()
        return self.status()

    def stop(self) -> dict[str, Any]:
        """标记运行时停止。"""
        with self._lock:
            self._status = "stopped"
        return self.status()

    # ------------------------------------------------------------------ 状态
    def status(self) -> dict[str, Any]:
        """运行状态概览（供 ``/harness/runtime`` 使用）。"""
        with self._lock:
            status = self._status
            started_at = self._started_at
            runner = self._runner
        scheduler = self._safe(task_scheduler.snapshot, {})
        provider, model = self._llm_info()
        return {
            "status": status,
            "started_at": _iso(started_at),
            "uptime_seconds": round((_utcnow() - started_at).total_seconds(), 2),
            "runner": type(runner).__name__ if runner is not None else "agent_runner",
            "config": self._config.to_dict(),
            "max_concurrency": scheduler.get(
                "max_concurrency", self._config.max_concurrency
            ),
            "running_tasks": scheduler.get("running", 0),
            "pending_tasks": scheduler.get("pending", 0),
            "total_tasks": scheduler.get("total", 0),
            "provider": provider,
            "model": model,
            "tools": self._safe(lambda: self._tool_count(), 0),
            "skills": self._safe(lambda: len(self._skill_list()), 0),
        }

    def snapshot(self) -> dict[str, Any]:
        """完整运行快照：运行时 + 各子系统状态。"""
        return {
            "runtime": self.status(),
            "scheduler": self._safe(task_scheduler.snapshot, {}),
            "tools": self._safe(self._tool_stats, {}),
            "skills": {"total": self._safe(lambda: len(self._skill_list()), 0)},
            "memory": self._safe(self._memory_stats, {}),
            "events": self._safe(self._event_stats, {}),
            "lifecycle": self._safe(self._lifecycle_snapshot, {}),
            "state": self._safe(self._state_snapshot, {}),
            "permissions": self._safe(self._permission_snapshot, {}),
            "llm": self._safe(self._llm_snapshot, {}),
            "metrics": self._safe(self._metrics_snapshot, {}),
            "generated_at": _iso(_utcnow()),
        }

    def health(self) -> dict[str, Any]:
        """轻量健康信息（不触发工具加载）。"""
        provider, model = self._llm_info()
        scheduler = self._safe(task_scheduler.stats, {})
        return {
            "status": "ok",
            "provider": provider,
            "model": model,
            "running_tasks": scheduler.get("by_status", {})
            .get("running", 0),
            "total_tasks": scheduler.get("total", 0),
            "config": self._config.to_dict(),
        }

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _safe(func: Callable[[], Any], default: Any) -> Any:
        """安全调用子组件，异常时返回默认值。"""
        try:
            return func()
        except Exception as exc:  # pragma: no cover - 观测接口必须稳定
            logger.warning("运行时组件读取失败(%s): %s", getattr(func, "__name__", "?"), exc)
            return default

    @staticmethod
    def _tool_count() -> int:
        """已注册工具数量（不触发业务工具加载）。"""
        from app.harness.tool_manager.tool_registry import tool_registry

        return tool_registry.count()

    @staticmethod
    def _tool_stats() -> dict[str, Any]:
        """工具管理器统计（会触发业务工具加载）。"""
        from app.harness.tool_manager.tool_manager import tool_manager

        stats = tool_manager.stats()
        stats["items"] = tool_manager.list_tools(Roles.ADMIN)
        return stats

    @staticmethod
    def _skill_list() -> list[dict[str, Any]]:
        """技能列表。"""
        from app.harness.skill_manager.skill_manager import skill_manager

        return skill_manager.list_skills()

    @staticmethod
    def _memory_stats() -> dict[str, Any]:
        """记忆统计。"""
        from app.harness.memory_manager.memory_manager import memory_manager

        return memory_manager.stats()

    @staticmethod
    def _event_stats() -> dict[str, Any]:
        """事件统计。"""
        from app.harness.event_manager.event_manager import event_manager

        return event_manager.stats()

    @staticmethod
    def _lifecycle_snapshot() -> dict[str, Any]:
        """生命周期快照。"""
        from app.harness.lifecycle.lifecycle_manager import lifecycle_manager

        return lifecycle_manager.snapshot()

    @staticmethod
    def _state_snapshot() -> dict[str, Any]:
        """状态快照。"""
        from app.harness.state_manager.state_manager import state_manager

        return state_manager.snapshot()

    @staticmethod
    def _permission_snapshot() -> dict[str, Any]:
        """权限快照（角色数量 + 策略数量，避免返回过大结构）。"""
        from app.harness.permission_manager.permission_manager import permission_manager

        snapshot = permission_manager.snapshot()
        return {
            "count": snapshot.get("count", 0),
            "roles": sorted((snapshot.get("roles") or {}).keys()),
            "overrides": snapshot.get("overrides", {}),
        }

    @staticmethod
    def _metrics_snapshot() -> dict[str, Any]:
        """指标快照。"""
        from app.monitor.metrics import metrics

        return metrics.snapshot()

    @staticmethod
    def _llm_info() -> tuple[str, str | None]:
        """LLM 提供方与模型名（不可用时返回 unknown）。"""
        try:
            from app.llm.llm_manager import llm_manager

            provider = str(llm_manager.provider)
            try:
                from app.llm.model_config import get_model_config

                model = get_model_config(provider).model
            except Exception:  # pragma: no cover
                model = None
            return provider, model
        except Exception as exc:  # pragma: no cover - LLM 层可选
            logger.debug("读取 LLM 信息失败: %s", exc)
            return "unknown", None

    @staticmethod
    def _llm_snapshot() -> dict[str, Any]:
        """LLM 详细状态。"""
        from app.llm.llm_manager import llm_manager

        provider, model = AgentRuntime._llm_info()
        return {
            "provider": provider,
            "model": model,
            "available": bool(llm_manager.is_available()),
        }


# 全局单例：其它模块直接 ``from app.harness.runtime.runtime import agent_runtime``
agent_runtime = AgentRuntime()
