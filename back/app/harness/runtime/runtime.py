"""
Agent 运行时：汇总运行状态、绑定执行器并提供整体快照。

本模块只做“编排与观测”，不实现具体业务：
各子系统的调用全部包在 try/except 中，任一子系统异常都不会影响
``/harness/runtime`` 等观测接口返回。

核心功能：
1. 绑定与获取 Agent 执行器，并维护运行状态（ready/running/stopped）与启动时间。
2. status() 汇总运行状态、调度器并发情况、LLM 提供方/模型及工具/技能数量。
3. snapshot() 聚合调度器、工具、技能、记忆、事件、生命周期、状态、权限、LLM 与指标快照。
4. health() 提供不影响工具加载的轻量健康检查信息。
5. _safe() 统一兜底子组件异常，保证观测接口稳定。

核心流程：
1. 运行时初始化与启动控制（AgentRuntime.__init__ / start / stop）
维护运行状态
初始化默认 ready 状态、started_at 与配置引用，start/stop 切换 running/stopped 状态并返回状态概览。

2. 执行器绑定（bind_runner / get_runner）
关联 Agent 执行器
bind_runner 保存自定义执行器并置为 running；get_runner 未绑定时延迟导入默认 agent_runner。

3. 状态概览（AgentRuntime.status）
汇总运行状态
读取调度器快照与 LLM 提供方/模型，输出状态、uptime、配置、并发与任务数、工具和技能数量。

4. 完整快照聚合（AgentRuntime.snapshot）
聚合各子系统状态
依次通过 _safe 调用调度器、工具、技能、记忆、事件、生命周期、状态、权限、LLM 与指标快照并附带生成时间。

5. 健康检查与安全兜底（health / _safe）
提供轻量观测
health 输出状态、模型与调度统计且不触发工具加载；_safe 捕获子组件异常并返回默认值。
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


# 获取当前 UTC 时间
def _utcnow() -> datetime:
    """当前 UTC 时间。"""
    return datetime.now(timezone.utc)


# 时间转换为 UTC ISO 字符串
def _iso(moment: datetime) -> str:
    """时间转 ISO 字符串。"""
    return moment.astimezone(timezone.utc).isoformat()


# Agent 运行环境
class AgentRuntime:
    """Agent 运行环境（进程内单例）。"""

    # ---- 初始化运行时状态与配置
    def __init__(self, config: RuntimeConfig | None = None) -> None:
        self._lock = threading.RLock()
        self._config = config or runtime_config
        self._runner: Any | None = None
        self._status = "ready"
        self._started_at = _utcnow()

    # ------------------------------------------------------------------ 配置
    # 当前运行参数
    @property
    def config(self) -> RuntimeConfig:
        """当前运行参数。"""
        return self._config

    # 绑定自定义 Agent 执行器
    def bind_runner(self, runner: Any) -> None:
        """绑定自定义 Agent 执行器（默认使用 ``agent_runner``）。"""
        with self._lock:
            self._runner = runner
            self._status = "running"
        logger.info("已绑定 Agent 执行器: %s", type(runner).__name__)

    # 获取当前执行器
    def get_runner(self) -> Any:
        """获取当前执行器（未绑定时返回默认 ``agent_runner``）。"""
        with self._lock:
            if self._runner is not None:
                return self._runner
        from app.harness.runtime.agent_runner import agent_runner

        return agent_runner

    # 标记运行时启动
    def start(self) -> dict[str, Any]:
        """标记运行时启动。"""
        with self._lock:
            self._status = "running"
            self._started_at = _utcnow()
        return self.status()

    # 标记运行时停止
    def stop(self) -> dict[str, Any]:
        """标记运行时停止。"""
        with self._lock:
            self._status = "stopped"
        return self.status()

    # ------------------------------------------------------------------ 状态
    # 运行状态概览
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

    # 完整运行快照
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

    # 轻量健康检查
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
    # 安全调用子组件（异常时返回默认值）
    @staticmethod
    def _safe(func: Callable[[], Any], default: Any) -> Any:
        """安全调用子组件，异常时返回默认值。"""
        try:
            return func()
        except Exception as exc:  # pragma: no cover - 观测接口必须稳定
            logger.warning("运行时组件读取失败(%s): %s", getattr(func, "__name__", "?"), exc)
            return default

    # 已注册工具数量
    @staticmethod
    def _tool_count() -> int:
        """已注册工具数量（不触发业务工具加载）。"""
        from app.harness.tool_manager.tool_registry import tool_registry

        return tool_registry.count()

    # 工具管理器统计
    @staticmethod
    def _tool_stats() -> dict[str, Any]:
        """工具管理器统计（会触发业务工具加载）。"""
        from app.harness.tool_manager.tool_manager import tool_manager

        stats = tool_manager.stats()
        stats["items"] = tool_manager.list_tools(Roles.ADMIN)
        return stats

    # 技能列表
    @staticmethod
    def _skill_list() -> list[dict[str, Any]]:
        """技能列表。"""
        from app.harness.skill_manager.skill_manager import skill_manager

        return skill_manager.list_skills()

    # 记忆统计
    @staticmethod
    def _memory_stats() -> dict[str, Any]:
        """记忆统计。"""
        from app.harness.memory_manager.memory_manager import memory_manager

        return memory_manager.stats()

    # 事件统计
    @staticmethod
    def _event_stats() -> dict[str, Any]:
        """事件统计。"""
        from app.harness.event_manager.event_manager import event_manager

        return event_manager.stats()

    # 生命周期快照
    @staticmethod
    def _lifecycle_snapshot() -> dict[str, Any]:
        """生命周期快照。"""
        from app.harness.lifecycle.lifecycle_manager import lifecycle_manager

        return lifecycle_manager.snapshot()

    # 状态快照
    @staticmethod
    def _state_snapshot() -> dict[str, Any]:
        """状态快照。"""
        from app.harness.state_manager.state_manager import state_manager

        return state_manager.snapshot()

    # 权限快照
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

    # 指标快照
    @staticmethod
    def _metrics_snapshot() -> dict[str, Any]:
        """指标快照。"""
        from app.monitor.metrics import metrics

        return metrics.snapshot()

    # LLM 提供方与模型名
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

    # LLM 详细状态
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
