"""沙箱门面：参数校验、并发控制、异常归一化与状态统计。

对外只暴露 :meth:`SandboxManager.execute` 等方法；权限与审批属于
``ToolManager`` 的职责，本模块不感知角色。

核心流程（execute）：
1. 校验开关状态、代码非空且不超过字节上限、超时参数合法。
2. 检查 Docker 可用性与本地镜像是否存在。
3. 通过信号量限制并发执行数量，避免同时运行过多容器。
4. 调用 ContainerRunner 执行，将基建异常统一转换为失败结果并记录统计。
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from app.harness.sandbox.container_runner import ContainerRunner
from app.harness.sandbox.docker_client import DockerClientProvider
from app.harness.sandbox.sandbox_config import SandboxConfig, SandboxConfigError
from app.harness.sandbox.sandbox_errors import SandboxError
from app.harness.sandbox.sandbox_result import SandboxResult

logger = logging.getLogger(__name__)


# 代码执行沙箱门面（线程安全，execute 永不抛异常）
class SandboxManager:
    """代码执行沙箱门面（线程安全，``execute`` 永不抛异常）。"""

    # 初始化门面（配置、Docker 提供者、容器执行器、并发信号量与统计计数）
    def __init__(
        self,
        config: SandboxConfig | None = None,
        provider: Any | None = None,
        runner: Any | None = None,
    ) -> None:
        self._config = config or SandboxConfig.from_settings()
        self._provider = provider or DockerClientProvider()
        self._runner = runner or ContainerRunner(self._provider, self._config)
        # 并发信号量：限制同时执行的沙箱容器数量
        self._semaphore = threading.BoundedSemaphore(
            max(1, int(self._config.max_concurrency))
        )
        self._stats_lock = threading.Lock()
        self._stats: dict[str, int] = {
            "total": 0,
            "success": 0,
            "failure": 0,
            "timeout": 0,
        }

    # 当前沙箱配置
    @property
    def config(self) -> SandboxConfig:
        return self._config

    # 脱敏后的只读配置
    def config_dict(self) -> dict[str, Any]:
        """脱敏后的只读配置。"""
        return self._config.to_dict()

    # ------------------------------------------------------------------ 执行
    # 在一次性容器中执行 Python 代码，任何异常都归一为失败结果
    def execute(
        self,
        code: str | None,
        timeout_seconds: int | None = None,
        *,
        actor: str | None = None,
        workspace_path: Any | None = None,
        image: str | None = None,
    ) -> SandboxResult:
        """在一次性容器中执行 Python 代码，任何异常都归一为失败结果。

        ``workspace_path`` 存在时挂载会话工作区并使用工作区镜像；
        安全模式（``python_execute``）不传该参数，行为保持不变。
        """
        started = time.perf_counter()
        image_name = image or self._config.image

        # 开关校验：沙箱或工作区未启用时直接返回基建错误
        if not self._config.enabled:
            return self._record(
                self._infra("SANDBOX_DISABLED", "沙箱未启用", started, image_name)
            )
        if workspace_path is not None and not self._config.workspace_enabled:
            return self._record(
                self._infra(
                    "WORKSPACE_DISABLED", "工作区沙箱未启用", started, image_name
                )
            )

        # 代码校验：必须为非空字符串且 UTF-8 字节数不超过上限
        text = code if isinstance(code, str) else ""
        if not text.strip():
            return self._record(
                self._infra("INVALID_CODE", "code 不能为空", started, image_name)
            )
        if len(text.encode("utf-8")) > self._config.max_code_bytes:
            return self._record(
                self._infra(
                    "INVALID_CODE",
                    f"code 超过长度上限（{self._config.max_code_bytes} 字节）",
                    started,
                    image_name,
                )
            )

        # 超时参数校验与钳制
        try:
            timeout = self._config.resolve_timeout(timeout_seconds)
        except SandboxConfigError as exc:
            return self._record(
                self._infra("INVALID_TIMEOUT", str(exc), started, image_name)
            )

        # 执行前检查 Docker 是否可用
        available, detail = self._safe_available()
        if not available:
            return self._record(
                self._infra(
                    "SANDBOX_UNAVAILABLE",
                    f"沙箱不可用: {detail or 'Docker 未就绪'}",
                    started,
                    image_name,
                )
            )

        # 执行前检查镜像是否已在本地存在
        if not self._safe_image_exists(image_name):
            return self._record(
                self._infra(
                    "IMAGE_MISSING",
                    f"沙箱镜像不存在: {image_name}",
                    started,
                    image_name,
                )
            )

        # 获取并发名额；等待超时则返回繁忙错误
        if not self._semaphore.acquire(timeout=timeout + 2):
            return self._record(
                self._infra(
                    "SANDBOX_BUSY",
                    f"沙箱繁忙：并发上限 {self._config.max_concurrency}",
                    started,
                    image_name,
                )
            )
        try:
            result = self._runner.run(
                text,
                timeout,
                workspace_path=workspace_path,
                image=image_name,
            )
        # 基建异常转换为带错误码的失败结果
        except SandboxError as exc:
            result = self._infra(exc.code, exc.message, started, image_name)
        # 其它未知异常兜底
        except Exception as exc:  # pragma: no cover - 兜底
            logger.warning("沙箱执行异常: %s", exc)
            result = self._infra(
                "SANDBOX_INTERNAL", f"沙箱执行异常: {exc}", started, image_name
            )
        finally:
            self._semaphore.release()

        logger.info(
            "沙箱执行完成 actor=%s success=%s exit=%s timed_out=%s %.0fms",
            actor or "-",
            result.success,
            result.exit_code,
            result.timed_out,
            result.duration_ms,
        )
        return self._record(result)

    # ------------------------------------------------------------------ 状态
    # 沙箱运行状态快照（Docker 不可用时如实报告，不抛异常）
    def status(self) -> dict[str, Any]:
        """沙箱运行状态快照（Docker 不可用时如实报告，不抛异常）。"""
        available, detail = self._safe_available()
        image_present = False
        workspace_present = False
        running = 0
        # Docker 可用时才检查镜像与运行中容器数量
        if available:
            image_present = self._safe_image_exists(self._config.image)
            workspace_present = self._safe_image_exists(
                self._config.workspace_image
            )
            running = self._safe_running_count()
        return {
            "enabled": self._config.enabled,
            "docker": {"available": available, "detail": detail},
            "image": {"name": self._config.image, "present": image_present},
            "workspace": {
                "enabled": self._config.workspace_enabled,
                "image": self._config.workspace_image,
                "present": workspace_present,
                "root": str(self._config.workspace_root),
                "ttl_days": self._config.workspace_ttl_days,
                "max_bytes": self._config.workspace_max_bytes,
                "max_file_bytes": self._config.workspace_max_file_bytes,
                "max_files": self._config.workspace_max_files,
            },
            "running": running,
            "max_concurrency": self._config.max_concurrency,
            "stats": self.stats(),
        }

    # 累计执行统计
    def stats(self) -> dict[str, int]:
        """累计执行统计。"""
        with self._stats_lock:
            return dict(self._stats)

    # 回收带沙箱标签的残留容器；异常时视为回收 0 个
    def cleanup_orphans(self) -> int:
        """回收带沙箱标签的残留容器；任何异常都视为回收 0 个。"""
        try:
            return int(self._provider.cleanup_orphans())
        except Exception as exc:  # pragma: no cover - provider 已兜底
            logger.warning("回收残留沙箱容器失败（已忽略）: %s", exc)
            return 0

    # ------------------------------------------------------------------ 内部
    # 记录一次执行统计（总数、成功/失败、超时）
    def _record(self, result: SandboxResult) -> SandboxResult:
        with self._stats_lock:
            self._stats["total"] += 1
            if result.success:
                self._stats["success"] += 1
            else:
                self._stats["failure"] += 1
            if result.timed_out:
                self._stats["timeout"] += 1
        return result

    # 快速构造沙箱基建错误结果
    def _infra(
        self,
        code: str,
        message: str,
        started: float,
        image: str | None = None,
    ) -> SandboxResult:
        return SandboxResult.infrastructure_error(
            code,
            message,
            duration_ms=(time.perf_counter() - started) * 1000,
            image=image or self._config.image,
        )

    # 安全探测 Docker 可用性（异常时返回不可用）
    def _safe_available(self) -> tuple[bool, str]:
        try:
            return self._provider.available()
        except Exception as exc:  # pragma: no cover - provider 已兜底
            return False, str(exc)

    # 安全检查本地镜像是否存在（异常时返回 False）
    def _safe_image_exists(self, image: str | None = None) -> bool:
        try:
            return bool(
                self._provider.image_exists(image or self._config.image)
            )
        except Exception:  # pragma: no cover - provider 已兜底
            return False

    # 安全统计运行中沙箱容器数量（异常时返回 0）
    def _safe_running_count(self) -> int:
        try:
            return int(self._provider.running_count())
        except Exception:  # pragma: no cover - provider 已兜底
            return 0


# 全局单例：工具层与 API 层共享同一份配置/统计/信号量
sandbox_manager = SandboxManager()

__all__ = ["SandboxManager", "sandbox_manager"]
