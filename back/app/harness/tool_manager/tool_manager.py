"""工具统一管理：对外提供工具列表、查询、执行与 OpenAI 工具声明。

职责：

* 首次访问时自动加载 ``app.tools`` 下的业务工具；
* 执行前做权限校验（admin 默认放行，agent/customer 走 access_policy）；
* 高风险工具对非 admin 角色创建人工审批单；
* 捕获全部异常并返回标准失败结果；
* 记录 metrics 指标并发布 ``tool.call`` / ``tool.result`` 事件。

核心流程（execute）：
1. 查找工具定义，不存在直接返回失败结果。
2. 发布 tool.call 事件并做角色权限校验。
3. 高风险工具对非 admin 角色创建审批单并返回待审批结果。
4. 通过 ToolExecutor 执行工具，最后统一收尾（统计、事件、日志）。
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from app.core.constants import EventType, Roles
from app.harness.tool_manager.tool_loader import ensure_tools_loaded
from app.harness.tool_manager.tool_registry import tool_registry
from app.harness.tool_manager.tool_result import error_result
from app.harness.tool_manager.tool_schema import ToolSpec
from app.harness.tool_manager.tool_executor import ToolExecutor

logger = logging.getLogger(__name__)


# 工具管理器：统一负责工具查询、权限校验、审批与执行
class ToolManager:
    """工具管理器（进程内单例）。"""

    # 初始化管理器内部执行器、锁与调用计数
    def __init__(self) -> None:
        self._executor = ToolExecutor()
        self._lock = threading.RLock()
        self._calls = 0
        self._failures = 0

    # ------------------------------------------------------------------ 查询
    # 列出工具元数据（先确保工具已加载，失败时返回空列表）
    def list_tools(self, role: str | None = None) -> list[dict[str, Any]]:
        """列出工具元数据（可按角色过滤）。"""
        try:
            ensure_tools_loaded()
            return [spec.to_dict() for spec in tool_registry.list(role)]
        except Exception as exc:  # pragma: no cover - 兜底
            logger.warning("读取工具列表失败: %s", exc)
            return []

    # 按名称获取工具定义
    def get(self, name: str) -> ToolSpec | None:
        """按名称获取工具定义。"""
        if not name:
            return None
        try:
            ensure_tools_loaded()
        except Exception:  # pragma: no cover
            pass
        return tool_registry.get(name)

    # 转换为 OpenAI function calling 的工具声明列表
    def to_openai_tools(self, role: str | None = None) -> list[dict[str, Any]]:
        """转换为 OpenAI function calling 的工具声明列表。"""
        tools: list[dict[str, Any]] = []
        for spec in self.list_tools(role):
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": spec["name"],
                        "description": spec["description"],
                        "parameters": spec["parameters"],
                    },
                }
            )
        return tools

    # ------------------------------------------------------------------ 执行
    # 执行工具：权限校验 + 审批 + 执行 + 统一收尾，任何异常都不抛出
    def execute(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        role: str = "admin",
        actor: str | None = None,
        run_id: str | None = None,
        skip_approval: bool = False,
    ) -> dict[str, Any]:
        """执行工具并返回标准结果（任何异常都不会抛出）。

        ``run_id`` 存在时，调用记录写入 ``tool_execution_logs``。
        """
        started = time.perf_counter()
        tool_name = str(name or "")
        arguments = dict(arguments or {})

        # 第一步：查找工具定义
        spec: ToolSpec | None = None
        try:
            spec = self.get(tool_name)
        except Exception as exc:  # pragma: no cover
            logger.warning("查找工具失败(%s): %s", tool_name, exc)

        if spec is None:
            return error_result(
                tool_name,
                f"工具不存在: {tool_name}",
                duration_ms=(time.perf_counter() - started) * 1000,
            )

        try:
            # 第二步：发布调用事件并校验权限
            self._publish(
                EventType.TOOL_CALL,
                {
                    "tool": spec.name,
                    "arguments": arguments,
                    "role": role,
                    "actor": actor,
                },
            )

            denial = self._check_permission(spec, role)
            if denial:
                result = error_result(
                    spec.name,
                    denial,
                    duration_ms=(time.perf_counter() - started) * 1000,
                )
                return self._finalize(spec, result, arguments, run_id)

            # 第三步：高风险工具对非 admin 角色需要人工审批
            if spec.requires_approval and role != Roles.ADMIN and not skip_approval:
                approval = self._request_approval(
                    spec, arguments, role=role, actor=actor, run_id=run_id
                )
                result = error_result(
                    spec.name,
                    f"高风险工具 {spec.name} 需要人工审批",
                    duration_ms=(time.perf_counter() - started) * 1000,
                )
                result["data"] = {
                    "approval_no": (approval or {}).get("approval_no"),
                    "status": (approval or {}).get("status", "pending"),
                }
                return self._finalize(spec, result, arguments, run_id)

            # 第四步：实际执行工具并统一收尾
            result = self._executor.execute(spec, arguments, role=role, actor=actor)
            return self._finalize(spec, result, arguments, run_id)
        # 兜底异常：任何异常都转换为失败结果，绝不让异常穿透
        except Exception as exc:  # pragma: no cover - 绝不让异常穿透
            logger.warning("工具执行流程异常(%s): %s", tool_name, exc)
            result = error_result(
                tool_name,
                f"工具执行失败: {exc}",
                duration_ms=(time.perf_counter() - started) * 1000,
            )
            return self._finalize(spec, result, arguments, run_id)

    # ------------------------------------------------------------------ 内部
    # 统一收尾：累计调用计数、记录指标、发布结果事件并写入执行日志
    def _finalize(
        self,
        spec: ToolSpec,
        result: dict[str, Any],
        arguments: dict[str, Any] | None = None,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        """统一收尾：指标记录 + 事件发布 + 调用计数 + 工具日志。"""
        duration = float(result.get("duration_ms") or 0.0)
        success = bool(result.get("success"))
        # 更新调用次数与失败次数统计
        with self._lock:
            self._calls += 1
            if not success:
                self._failures += 1

        # 记录指标（metrics 模块失败不影响结果）
        try:
            from app.monitor.metrics import metrics

            metrics.record_tool_call(spec.name, success, duration)
        except Exception:  # pragma: no cover
            pass

        # 发布工具结果事件
        self._publish(
            EventType.TOOL_RESULT,
            {
                "tool": spec.name,
                "success": success,
                "duration_ms": duration,
                "error": result.get("error"),
                "data": result.get("data"),
            },
        )
        self._log_execution(spec, result, arguments or {}, run_id)
        return result

    # 在 run_id 存在时写入 tool_execution_logs 表（失败不影响工具结果）
    @staticmethod
    def _log_execution(
        spec: ToolSpec,
        result: dict[str, Any],
        arguments: dict[str, Any],
        run_id: str | None,
    ) -> None:
        """run_id 存在时写入 tool_execution_logs；失败不影响工具结果。"""
        if not run_id:
            return
        try:
            # 延迟导入数据库与模型，避免模块加载时依赖外部环境
            from datetime import datetime, timedelta, timezone

            from sqlalchemy import select

            from app.database.postgres.connection import session_scope
            from app.database.postgres.models import AgentRun, ToolExecutionLog

            duration = float(result.get("duration_ms") or 0.0)
            finished_at = datetime.now(timezone.utc)
            started_at = finished_at - timedelta(milliseconds=duration)
            with session_scope() as session:
                # 根据 run_id 查找 Agent 运行记录，不存在则跳过写入
                run = session.execute(
                    select(AgentRun).where(AgentRun.run_id == str(run_id))
                ).scalar_one_or_none()
                if run is None:
                    return
                session.add(
                    ToolExecutionLog(
                        run_id=run.run_id,
                        tool_name=spec.name,
                        tool_type=spec.permission or "tool",
                        input_params=arguments,
                        output_result={
                            "data": result.get("data"),
                            "error": result.get("error"),
                        },
                        status="succeeded" if result.get("success") else "failed",
                        error_message=result.get("error"),
                        duration_ms=int(duration),
                        started_at=started_at,
                        finished_at=finished_at,
                    )
                )
        except Exception as exc:  # pragma: no cover - 依赖环境
            logger.debug("工具执行日志写入失败（已忽略）: %s", exc)

    # 权限校验：admin 直接放行，其它角色依次检查权限策略；异常时安全拒绝
    def _check_permission(self, spec: ToolSpec, role: str) -> str | None:
        """权限校验；返回拒绝原因，通过时返回 ``None``。

        数据库 RBAC 优先，内置策略兜底；权限模块异常时安全拒绝。
        """
        if role == Roles.ADMIN:
            return None
        try:
            from app.harness.permission_manager.permission_manager import (
                permission_manager,
            )

            # 依次匹配权限标识、工具级权限与通用 execute 权限
            if permission_manager.is_permission_allowed(role, spec.permission):
                return None
            if permission_manager.is_permission_allowed(role, f"tool:{spec.name}"):
                return None
            if permission_manager.is_allowed(role, spec.name, "execute"):
                return None
        except Exception as exc:  # pragma: no cover - 权限模块异常时安全拒绝
            logger.warning("工具权限校验异常(%s): %s", spec.name, exc)
            return f"权限校验失败，已拒绝执行工具 {spec.name}"
        return f"角色 {role} 没有权限执行工具 {spec.name}"

    # 为高风险工具创建人工审批单（失败返回 None）
    def _request_approval(
        self,
        spec: ToolSpec,
        arguments: dict[str, Any],
        *,
        role: str,
        actor: str | None,
        run_id: str | None = None,
    ) -> dict[str, Any] | None:
        """为高风险工具创建审批单。"""
        try:
            from app.harness.permission_manager.approval_manager import approval_manager

            return approval_manager.request(
                spec.name,
                arguments,
                reason=f"角色 {role} 请求执行高风险工具 {spec.name}",
                risk_level=spec.risk_level,
                requested_by=actor or role,
                role=role,
                run_id=run_id,
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("创建审批单失败(%s): %s", spec.name, exc)
            return None

    # 发布工具事件（通过事件管理器，失败仅告警）
    @staticmethod
    def _publish(event_type: str, payload: dict[str, Any]) -> None:
        """发布工具事件（失败仅告警）。"""
        try:
            from app.harness.event_manager.event_manager import event_manager

            event_manager.publish(
                event_type, payload, source="tool_manager"
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("工具事件发布失败(%s): %s", event_type, exc)

    # 工具调用统计快照（注册数、调用数、失败数、成功率与风险分布）
    def stats(self) -> dict[str, Any]:
        """工具调用统计快照。"""
        with self._lock:
            calls, failures = self._calls, self._failures
        tools = self.list_tools()
        # 按风险等级统计工具数量
        by_risk: dict[str, int] = {}
        for item in tools:
            key = str(item.get("risk_level") or "low")
            by_risk[key] = by_risk.get(key, 0) + 1
        return {
            "registered": len(tools),
            "calls": calls,
            "failures": failures,
            "success_rate": round((calls - failures) / calls, 4) if calls else 0.0,
            "by_risk": by_risk,
        }


# 全局单例：其它模块直接 ``from app.harness.tool_manager.tool_manager import tool_manager``
tool_manager = ToolManager()
