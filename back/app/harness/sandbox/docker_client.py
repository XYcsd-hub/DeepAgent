"""Docker 客户端：懒加载、可用性探测与镜像检查。

Docker 不是应用启动的硬依赖：不可用时只返回原因，由工具层降级为
``SANDBOX_UNAVAILABLE``，不影响其它业务能力。

核心功能：
1. client：线程安全地懒加载 Docker 客户端，创建失败抛 SandboxError。
2. available：探测 Docker 是否可用并返回版本号或失败原因。
3. image_exists / running_count：检查本地镜像是否存在、统计运行中的沙箱容器。
4. cleanup_orphans：按标签强制删除残留的沙箱容器。
5. close：关闭客户端并重置内部缓存。

核心流程：
1. 懒加载客户端（client / _from_env）
获取 Docker 客户端
client 在首次调用时加锁通过 _from_env 或注入工厂创建客户端，失败抛出 SANDBOX_UNAVAILABLE 的 SandboxError，并缓存实例。

2. 可用性探测（available / _version）
检测 Docker 服务
调用 client().ping() 判断可用性，成功时通过 _version 读取版本号，失败返回错误原因。

3. 镜像与容器检查（image_exists / running_count）
查询本地资源
image_exists 通过 images.get 检查本地镜像，running_count 按标签统计运行中的沙箱容器。

4. 残留容器回收（cleanup_orphans）
清理异常退出残留
按标签列出全部容器并逐个 force 删除，单个失败记录告警并继续，返回成功删除数量。

5. 客户端关闭（DockerClientProvider.close）
释放连接缓存
在锁内取出并清空客户端引用，调用 client.close()，异常仅告警。
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from app.harness.sandbox.sandbox_errors import SandboxError

logger = logging.getLogger(__name__)


# 按环境变量/Docker Desktop 默认配置创建客户端
def _from_env() -> Any:
    """按环境变量/Docker Desktop 默认配置创建客户端。"""
    import docker

    return docker.from_env()


# 线程安全的 Docker 客户端提供者
class DockerClientProvider:
    """线程安全的 Docker 客户端提供者。"""

    # 初始化提供者（可注入自定义客户端工厂，便于测试）
    def __init__(self, client_factory: Callable[[], Any] | None = None) -> None:
        self._client_factory = client_factory
        self._client: Any | None = None
        self._lock = threading.Lock()

    # 返回 Docker 客户端；首次调用时懒加载创建，失败抛 SandboxError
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

    # 探测 Docker 是否可用，返回 (是否可用, 版本或原因)
    def available(self) -> tuple[bool, str]:
        """探测 Docker 是否可用，返回 ``(是否可用, 版本或原因)``。"""
        try:
            client = self.client()
            client.ping()
        except Exception as exc:
            return False, str(exc)
        return True, self._version(client)

    # 检查镜像是否已存在于本地（不触发 pull）
    def image_exists(self, image: str) -> bool:
        """检查镜像是否已存在于本地（不触发 pull）。"""
        try:
            self.client().images.get(image)
        except Exception:
            return False
        return True

    # 统计带沙箱标签的运行中容器数量
    def running_count(self, label: str = "harness.sandbox=true") -> int:
        """统计带沙箱标签的运行中容器数量。"""
        try:
            return len(self.client().containers.list(filters={"label": label}))
        except Exception:
            return 0

    # 强制删除带沙箱标签的残留容器，返回成功删除的数量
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

    # 关闭客户端并重置缓存（失败仅告警）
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

    # 读取 Docker 版本号，失败时返回 available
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
