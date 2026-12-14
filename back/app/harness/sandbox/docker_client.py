"""Docker 客户端：懒加载、可用性探测与镜像检查。

Docker 不是应用启动的硬依赖：不可用时只返回原因，由工具层降级为
``SANDBOX_UNAVAILABLE``，不影响其它业务能力。
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from app.harness.sandbox.sandbox_errors import SandboxError

logger = logging.getLogger(__name__)


def _from_env() -> Any:
    """按环境变量/Docker Desktop 默认配置创建客户端。"""
    import docker

    return docker.from_env()


class DockerClientProvider:
    """线程安全的 Docker 客户端提供者。"""

    def __init__(self, client_factory: Callable[[], Any] | None = None) -> None:
        self._client_factory = client_factory
        self._client: Any | None = None
        self._lock = threading.Lock()

    def client(self) -> Any:
        """返回 DockerClient；创建失败时抛 ``SandboxError``。"""
        client = self._client
        if client is not None:
            return client
        with self._lock:
            if self._client is None:
                factory = self._client_factory or _from_env
                try:
                    self._client = factory()
                except Exception as exc:  # pragma: no cover - 依赖本机环境
                    raise SandboxError(
                        "SANDBOX_UNAVAILABLE", f"Docker 不可用: {exc}"
                    ) from exc
        return self._client

    def available(self) -> tuple[bool, str]:
        """探测 Docker 是否可用，返回 ``(是否可用, 版本或原因)``。"""
        try:
            client = self.client()
            client.ping()
        except Exception as exc:
            return False, str(exc)
        return True, self._version(client)

    def image_exists(self, image: str) -> bool:
        """检查镜像是否已存在于本地（不触发 pull）。"""
        try:
            self.client().images.get(image)
        except Exception:
            return False
        return True

    def running_count(self, label: str = "harness.sandbox=true") -> int:
        """统计带沙箱标签的运行中容器数量。"""
        try:
            return len(self.client().containers.list(filters={"label": label}))
        except Exception:
            return 0

    def cleanup_orphans(self, label: str = "harness.sandbox=true") -> int:
        """强制删除带沙箱标签的残留容器，返回成功删除的数量。

        沙箱容器是随请求创建的一次性容器，进程正常退出时由执行器在
        ``finally`` 中删除；若进程被强杀，容器会由 Docker 守护进程保留。
        启动/关闭时按标签回收即可兜底。单个删除失败不影响其余容器。
        """
        try:
            containers = self.client().containers.list(
                all=True, filters={"label": label}
            )
        except Exception as exc:
            logger.warning("列出残留沙箱容器失败（已忽略）: %s", exc)
            return 0

        removed = 0
        for container in containers:
            try:
                container.remove(force=True)
            except Exception as exc:  # pragma: no cover - 依赖本机环境
                logger.warning("删除残留沙箱容器失败（已忽略）: %s", exc)
                continue
            removed += 1
        if removed:
            logger.info("已回收残留沙箱容器 %s 个", removed)
        return removed

    def close(self) -> None:
        """关闭客户端（失败仅告警）。"""
        with self._lock:
            client, self._client = self._client, None
        if client is None:
            return
        try:
            client.close()
        except Exception as exc:  # pragma: no cover - 依赖本机环境
            logger.warning("关闭 Docker 客户端失败（已忽略）: %s", exc)

    @staticmethod
    def _version(client: Any) -> str:
        try:
            payload = client.version()
        except Exception:
            return "available"
        if isinstance(payload, dict):
            return str(payload.get("Version") or "available")
        return "available"


__all__ = ["DockerClientProvider"]
