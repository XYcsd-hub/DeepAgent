"""容器执行器：一次性容器的创建、等待、日志采集与销毁。

这里只处理 Docker 机制，不做参数校验与并发控制（由 ``SandboxManager`` 负责）。
任何基建异常都会转换为 :class:`SandboxError`，便于上层映射为错误码。

核心流程：
1. 以只读根文件系统、非 root 用户、受限内存/CPU/PID 等安全参数创建容器。
2. 传入工作区路径时读写挂载到 /workspace，并启动配额看门狗监控用量。
3. 等待容器执行完成，超时则强制 kill 并返回超时结果。
4. 采集 stdout/stderr（按字节截断）、判断退出码或配额超限，最后强制清理容器。
"""

from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path
from typing import Any

from app.harness.sandbox.sandbox_config import SandboxConfig
from app.harness.sandbox.sandbox_errors import SandboxError
from app.harness.sandbox.sandbox_result import SandboxResult, truncate_output
from app.harness.sandbox.workspace_monitor import WorkspaceMonitor

logger = logging.getLogger(__name__)

# 沙箱容器统一标签：用于识别并回收残留容器
_CONTAINER_LABEL = {"harness.sandbox": "true"}
# 临时目录挂载选项：可读写、禁止执行、禁止提权、限制 16MB
_TMPFS_OPTIONS = "rw,noexec,nosuid,size=16m"


# 单次容器执行的 Docker 机制封装
class ContainerRunner:
    """单次容器执行的 Docker 机制封装。"""

    # 初始化执行器（持有 Docker 提供者与沙箱配置）
    def __init__(self, provider: Any, config: SandboxConfig) -> None:
        self._provider = provider
        self._config = config

    # 执行代码并返回结果；基建异常抛 SandboxError
    def run(
        self,
        code: str,
        timeout_seconds: int,
        *,
        workspace_path: Path | None = None,
        image: str | None = None,
    ) -> SandboxResult:
        """执行代码并返回结果；基建异常抛 ``SandboxError``。

        ``workspace_path`` 存在时以读写方式挂载到 ``/workspace``，并在执行
        期间启动配额看门狗；``image`` 用于工作区场景切换到预装依赖的镜像。
        """
        started = time.perf_counter()
        image_name = image or self._config.image
        container: Any | None = None
        monitor: WorkspaceMonitor | None = None
        try:
            # 获取 Docker 客户端并组装容器安全限制参数
            client = self._provider.client()
            run_kwargs = self._security_limits()
            # 工作区模式：把宿主机目录读写挂载到容器 /workspace 并设为工作目录
            if workspace_path is not None:
                host_path = str(Path(workspace_path).resolve())
                run_kwargs["volumes"] = {
                    host_path: {"bind": "/workspace", "mode": "rw"}
                }
                run_kwargs["working_dir"] = "/workspace"
            # 以 -I 隔离模式运行 Python，并让容器后台执行以便控制超时
            container = client.containers.run(
                image_name,
                command=["python", "-I", "-c", code],
                detach=True,
                name=f"cs-sandbox-{uuid.uuid4().hex[:8]}",
                labels=dict(_CONTAINER_LABEL),
                **run_kwargs,
            )
            # 工作区模式：启动后台配额看门狗，超限时 kill 容器
            if workspace_path is not None:
                monitor = WorkspaceMonitor(
                    workspace_path,
                    max_bytes=self._config.workspace_max_bytes,
                    max_files=self._config.workspace_max_files,
                    on_exceed=lambda: self._safe_kill(container),
                )
                monitor.start()
            try:
                status = container.wait(timeout=timeout_seconds)
            # 等待超时：强制终止容器并返回超时结果
            except TimeoutError:
                return self._timeout_result(container, started, image_name)
            # docker-py 抛出的异常也可能表示超时，需要识别后分流
            except Exception as exc:
                if _is_timeout_error(exc):
                    return self._timeout_result(container, started, image_name)
                raise _map_error(exc) from exc
            # 容器已结束：停止看门狗并在超配额时返回配额超限结果
            if monitor is not None:
                monitor.stop()
                if monitor.exceeded:
                    return self._quota_result(
                        container, status, started, image_name
                    )
            return self._completed_result(container, status, started, image_name)
        # SandboxError 直接向上抛出，其它异常统一映射为带错误码的 SandboxError
        except SandboxError:
            raise
        except Exception as exc:
            raise _map_error(exc) from exc
        # 无论如何都要停止看门狗并删除容器，避免资源泄漏
        finally:
            if monitor is not None:
                monitor.stop()
            if container is not None:
                self._cleanup(container)

    # ------------------------------------------------------------------ 结果
    # 构造正常结束的结果：退出码为 0 视为成功
    def _completed_result(
        self, container: Any, status: Any, started: float, image: str
    ) -> SandboxResult:
        exit_code = _extract_exit_code(status)
        stdout, stderr, truncated = self._collect_output(container)
        success = exit_code == 0
        duration = (time.perf_counter() - started) * 1000
        return SandboxResult(
            success=success,
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code,
            timed_out=False,
            duration_ms=duration,
            truncated=truncated,
            error=None if success else f"Python 执行失败（exit_code={exit_code}）",
            image=image,
        )

    # 构造超时结果：强制 kill 容器并尽量采集已有输出
    def _timeout_result(
        self, container: Any, started: float, image: str
    ) -> SandboxResult:
        try:
            container.kill()
        except Exception as exc:  # pragma: no cover - 容器可能已退出
            logger.warning("沙箱容器 kill 失败（已忽略）: %s", exc)
        try:
            container.wait(timeout=3)
        except Exception:  # pragma: no cover - 清理尽力而为
            pass
        stdout, stderr, truncated = self._collect_output(container)
        duration = (time.perf_counter() - started) * 1000
        return SandboxResult(
            success=False,
            stdout=stdout,
            stderr=stderr,
            exit_code=None,
            timed_out=True,
            duration_ms=duration,
            truncated=truncated,
            error="执行超时",
            image=image,
            error_code="SANDBOX_TIMEOUT",
        )

    # 构造工作区配额超限结果
    def _quota_result(
        self, container: Any, status: Any, started: float, image: str
    ) -> SandboxResult:
        exit_code = _extract_exit_code(status)
        stdout, stderr, truncated = self._collect_output(container)
        duration = (time.perf_counter() - started) * 1000
        return SandboxResult(
            success=False,
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code,
            timed_out=False,
            duration_ms=duration,
            truncated=truncated,
            error="工作区超出配额限制，执行已终止",
            image=image,
            error_code="WORKSPACE_QUOTA_EXCEEDED",
        )

    # 采集标准输出与标准错误，并按最大输出字节数截断
    def _collect_output(self, container: Any) -> tuple[str, str, bool]:
        stdout, out_truncated = truncate_output(
            _safe_logs(container, stdout=True), self._config.max_output_bytes
        )
        stderr, err_truncated = truncate_output(
            _safe_logs(container, stderr=True), self._config.max_output_bytes
        )
        return stdout, stderr, out_truncated or err_truncated

    # ------------------------------------------------------------------ 配置
    # 生成容器安全限制参数（断网、只读根文件系统、降权、资源配额等）
    def _security_limits(self) -> dict[str, Any]:
        memory = f"{self._config.memory_mb}m"
        return {
            "network_disabled": not self._config.network_enabled,
            "read_only": True,
            "tmpfs": {"/tmp": _TMPFS_OPTIONS},
            "user": "65534:65534",
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "mem_limit": memory,
            "memswap_limit": memory,
            "nano_cpus": int(self._config.cpus * 1_000_000_000),
            "pids_limit": self._config.pids_limit,
            "environment": {
                "PYTHONUNBUFFERED": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "HOME": "/tmp",
                "MPLCONFIGDIR": "/tmp/matplotlib",
            },
            "working_dir": "/tmp",
        }

    # 安全 kill 容器：区分容器已退出与其它失败情况
    @staticmethod
    def _safe_kill(container: Any) -> None:
        try:
            container.kill()
        except Exception as exc:  # pragma: no cover - 容器可能已退出
            if "is not running" in str(exc).lower():
                logger.debug("沙箱容器已退出，无需 kill")
            else:
                logger.warning("沙箱容器 kill 失败（已忽略）: %s", exc)

    # 强制删除容器（清理尽力而为）
    def _cleanup(self, container: Any) -> None:
        try:
            container.remove(force=True)
        except Exception as exc:  # pragma: no cover - 清理尽力而为
            logger.warning("沙箱容器清理失败（可能需人工回收）: %s", exc)


# ---------------------------------------------------------------------- 工具函数
# 尽力读取容器的某一个输出流，失败返回空字节串
def _safe_logs(container: Any, *, stdout: bool = False, stderr: bool = False) -> bytes:
    """尽力读取单个输出流，失败返回空字节串。"""
    try:
        return container.logs(stdout=stdout, stderr=stderr) or b""
    except Exception:  # pragma: no cover - 容器可能已被移除
        return b""


# 从 container.wait 的返回值中提取退出码，解析失败返回 -1
def _extract_exit_code(status: Any) -> int:
    if isinstance(status, dict):
        value = status.get("StatusCode")
        if value is not None:
            try:
                return int(value)
            except (TypeError, ValueError):
                pass
    return -1


# 识别 wait 超时异常（兼容 requests/urllib3 不同版本的异常类型）
def _is_timeout_error(exc: Exception) -> bool:
    """识别 wait 超时。

    docker-py 在不同平台/版本上可能抛 ``requests.Timeout``，也可能把
    urllib3 的 ``ReadTimeoutError`` 包装成 ``requests.ConnectionError``，
    因此沿异常链逐层判断，并兜底匹配 "timed out" 文本。
    """
    try:
        from requests.exceptions import Timeout as RequestsTimeout
    except Exception:  # pragma: no cover - requests 为 docker 的依赖
        RequestsTimeout = ()  # type: ignore[assignment]
    try:
        from urllib3.exceptions import (
            ConnectTimeoutError,
            ReadTimeoutError,
        )
        from urllib3.exceptions import (
            TimeoutError as Urllib3Timeout,
        )
    except Exception:  # pragma: no cover - urllib3 为 docker 的依赖
        ConnectTimeoutError = ReadTimeoutError = Urllib3Timeout = ()  # type: ignore[assignment]

    # 沿异常链逐层检查类型与错误文本，防止循环引用
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, TimeoutError):
            return True
        if RequestsTimeout and isinstance(current, RequestsTimeout):
            return True
        if ReadTimeoutError and isinstance(
            current, (ConnectTimeoutError, ReadTimeoutError, Urllib3Timeout)
        ):
            return True
        if "timed out" in str(current).lower():
            return True
        current = current.__cause__ or current.__context__
    return False


# 把 Docker/运行时异常映射为带错误码的 SandboxError
def _map_error(exc: Exception) -> SandboxError:
    """把 Docker/运行时异常映射为带错误码的 ``SandboxError``。"""
    name = type(exc).__name__
    if name == "ImageNotFound":
        return SandboxError("IMAGE_MISSING", f"沙箱镜像不存在: {exc}")
    if name in {"DockerException", "APIError", "NotFound"}:
        return SandboxError("SANDBOX_UNAVAILABLE", f"Docker 执行失败: {exc}")
    return SandboxError("SANDBOX_UNAVAILABLE", f"沙箱执行失败: {exc}")


__all__ = ["ContainerRunner"]
