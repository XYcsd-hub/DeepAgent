"""沙箱配置：从全局 ``settings`` 收敛并校验参数。

设计原则：

* 所有边界值在进入执行器前完成校验，执行器只处理合法值；
* 非法配置回退默认值并记录告警，避免一个错误的环境变量拖垮服务；
* ``SandboxConfig`` 不可变，可在多线程间安全共享。

核心功能：
1. from_settings：从全局 settings 读取 sandbox_* 字段，非法值回退默认并告警。
2. resolve_timeout：校验并钳制调用方指定的超时时间。
3. workspace_root / workspace_ttl_seconds：解析工作区根目录与 TTL 秒数。
4. to_dict：输出脱敏后的只读配置，供管理接口返回。

核心流程：
1. 默认配置定义（SandboxConfig / DEFAULT_IMAGE）
声明沙箱参数默认值
冻结数据类定义镜像、超时、内存、CPU、PID、代码/输出大小、并发、网络与工作区相关配额字段。

2. 从全局配置加载（SandboxConfig.from_settings）
校验并收敛配置
读取 settings 的 sandbox_* 字段，数值项经 _positive_int / _positive_float 校验，非法值回退默认并告警，空镜像回退默认镜像。

3. 超时解析（resolve_timeout）
校验调用方超时
未指定时返回默认超时与上限的较小值，非正整数抛出 SandboxConfigError，超出上限时钳制到 max_timeout_seconds。

4. 工作区路径与序列化（workspace_root / workspace_ttl_seconds / to_dict）
解析工作区与输出配置
workspace_root 把相对目录基于 BACKEND_DIR 解析为绝对路径，workspace_ttl_seconds 按天数换算秒数，to_dict 输出脱敏配置。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# 默认容器镜像
DEFAULT_IMAGE = "python:3.12.16-bookworm"


# 沙箱配置或调用参数不合法
class SandboxConfigError(ValueError):
    """沙箱配置或调用参数不合法。"""


# 沙箱运行配置（不可变，可跨线程安全共享）
@dataclass(frozen=True)
class SandboxConfig:
    """沙箱运行配置（不可变）。"""

    enabled: bool = True
    image: str = DEFAULT_IMAGE
    timeout_seconds: int = 10
    max_timeout_seconds: int = 30
    memory_mb: int = 256
    cpus: float = 0.5
    pids_limit: int = 64
    max_code_bytes: int = 65536
    max_output_bytes: int = 65536
    max_concurrency: int = 2
    network_enabled: bool = False
    # ---- 工作区（P1） ----
    workspace_enabled: bool = True
    workspace_image: str = "harness-sandbox:p1"
    workspace_dir: str = "data/sandboxes"
    workspace_ttl_days: int = 7
    workspace_max_bytes: int = 104857600
    workspace_max_file_bytes: int = 20971520
    workspace_max_files: int = 1000

    # 从全局配置对象读取 sandbox_* 字段（缺省时使用默认值）
    @classmethod
    def from_settings(cls, settings_obj: Any = None) -> "SandboxConfig":
        """从全局配置对象读取 ``sandbox_*`` 字段（缺省时使用默认值）。"""
        if settings_obj is None:
            from app.core.config import settings as settings_obj

        defaults = cls()
        # 读取镜像名；为空时回退默认镜像并告警
        image = str(
            getattr(settings_obj, "sandbox_image", defaults.image) or ""
        ).strip()
        if not image:
            logger.warning("SANDBOX_IMAGE 为空，回退默认镜像 %s", defaults.image)
            image = defaults.image

        # 数值型配置统一经 _positive_int / _positive_float 校验，非法时回退默认
        return cls(
            enabled=bool(
                getattr(settings_obj, "sandbox_enabled", defaults.enabled)
            ),
            image=image,
            timeout_seconds=_positive_int(
                getattr(settings_obj, "sandbox_timeout_seconds", None),
                defaults.timeout_seconds,
                "SANDBOX_TIMEOUT_SECONDS",
            ),
            max_timeout_seconds=_positive_int(
                getattr(settings_obj, "sandbox_max_timeout_seconds", None),
                defaults.max_timeout_seconds,
                "SANDBOX_MAX_TIMEOUT_SECONDS",
            ),
            memory_mb=_positive_int(
                getattr(settings_obj, "sandbox_memory_mb", None),
                defaults.memory_mb,
                "SANDBOX_MEMORY_MB",
            ),
            cpus=_positive_float(
                getattr(settings_obj, "sandbox_cpus", None),
                defaults.cpus,
                "SANDBOX_CPUS",
            ),
            pids_limit=_positive_int(
                getattr(settings_obj, "sandbox_pids_limit", None),
                defaults.pids_limit,
                "SANDBOX_PIDS_LIMIT",
            ),
            max_code_bytes=_positive_int(
                getattr(settings_obj, "sandbox_max_code_bytes", None),
                defaults.max_code_bytes,
                "SANDBOX_MAX_CODE_BYTES",
            ),
            max_output_bytes=_positive_int(
                getattr(settings_obj, "sandbox_max_output_bytes", None),
                defaults.max_output_bytes,
                "SANDBOX_MAX_OUTPUT_BYTES",
            ),
            max_concurrency=_positive_int(
                getattr(settings_obj, "sandbox_max_concurrency", None),
                defaults.max_concurrency,
                "SANDBOX_MAX_CONCURRENCY",
            ),
            network_enabled=bool(
                getattr(settings_obj, "sandbox_network_enabled", defaults.network_enabled)
            ),
            workspace_enabled=bool(
                getattr(
                    settings_obj,
                    "sandbox_workspace_enabled",
                    defaults.workspace_enabled,
                )
            ),
            workspace_image=str(
                getattr(
                    settings_obj, "sandbox_workspace_image", defaults.workspace_image
                )
                or defaults.workspace_image
            ).strip()
            or defaults.workspace_image,
            workspace_dir=str(
                getattr(settings_obj, "sandbox_workspace_dir", defaults.workspace_dir)
                or defaults.workspace_dir
            ).strip()
            or defaults.workspace_dir,
            workspace_ttl_days=_positive_int(
                getattr(settings_obj, "sandbox_workspace_ttl_days", None),
                defaults.workspace_ttl_days,
                "SANDBOX_WORKSPACE_TTL_DAYS",
            ),
            workspace_max_bytes=_positive_int(
                getattr(settings_obj, "sandbox_workspace_max_bytes", None),
                defaults.workspace_max_bytes,
                "SANDBOX_WORKSPACE_MAX_BYTES",
            ),
            workspace_max_file_bytes=_positive_int(
                getattr(settings_obj, "sandbox_workspace_max_file_bytes", None),
                defaults.workspace_max_file_bytes,
                "SANDBOX_WORKSPACE_MAX_FILE_BYTES",
            ),
            workspace_max_files=_positive_int(
                getattr(settings_obj, "sandbox_workspace_max_files", None),
                defaults.workspace_max_files,
                "SANDBOX_WORKSPACE_MAX_FILES",
            ),
        )

    # 解析调用方指定的超时；未指定用默认值，超过上限时钳制
    def resolve_timeout(self, requested: int | None) -> int:
        """解析调用方指定的超时；未指定时用默认值，超出上限时钳制。"""
        if requested is None:
            return min(self.timeout_seconds, self.max_timeout_seconds)
        # 拒绝 bool 与非整数，并要求必须为正数
        if isinstance(requested, bool) or not isinstance(requested, int):
            raise SandboxConfigError("timeout_seconds 必须是正整数")
        if requested <= 0:
            raise SandboxConfigError("timeout_seconds 必须是正整数")
        return min(requested, self.max_timeout_seconds)

    # 工作区根目录（相对路径基于后端目录解析）
    @property
    def workspace_root(self) -> Path:
        """工作区根目录（相对路径基于后端目录解析）。"""
        path = Path(self.workspace_dir)
        if not path.is_absolute():
            from app.core.config import BACKEND_DIR

            path = BACKEND_DIR / path
        return path

    # 工作区 TTL 秒数（由天数换算）
    @property
    def workspace_ttl_seconds(self) -> int:
        return int(self.workspace_ttl_days) * 24 * 3600

    # 脱敏后的只读配置（供管理接口返回）
    def to_dict(self) -> dict[str, Any]:
        """脱敏后的只读配置（供管理接口返回）。"""
        return {
            "enabled": self.enabled,
            "image": self.image,
            "timeout_seconds": self.timeout_seconds,
            "max_timeout_seconds": self.max_timeout_seconds,
            "memory_mb": self.memory_mb,
            "cpus": self.cpus,
            "pids_limit": self.pids_limit,
            "max_code_bytes": self.max_code_bytes,
            "max_output_bytes": self.max_output_bytes,
            "max_concurrency": self.max_concurrency,
            "network_enabled": self.network_enabled,
            "workspace": {
                "enabled": self.workspace_enabled,
                "image": self.workspace_image,
                "dir": str(self.workspace_root),
                "ttl_days": self.workspace_ttl_days,
                "max_bytes": self.workspace_max_bytes,
                "max_file_bytes": self.workspace_max_file_bytes,
                "max_files": self.workspace_max_files,
            },
        }


# 转换为正整数；非法值回退默认并告警
def _positive_int(value: Any, default: int, name: str) -> int:
    """转换为正整数；非法值回退默认并告警。"""
    try:
        number = int(value)
    except (TypeError, ValueError):
        if value is not None:
            logger.warning("%s 非法(%r)，回退 %s", name, value, default)
        return default
    if number <= 0:
        logger.warning("%s 必须为正整数(%r)，回退 %s", name, value, default)
        return default
    return number


# 转换为正浮点数；非法值回退默认并告警
def _positive_float(value: Any, default: float, name: str) -> float:
    """转换为正浮点数；非法值回退默认并告警。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        if value is not None:
            logger.warning("%s 非法(%r)，回退 %s", name, value, default)
        return default
    if number <= 0:
        logger.warning("%s 必须为正数(%r)，回退 %s", name, value, default)
        return default
    return number


__all__ = ["SandboxConfig", "SandboxConfigError", "DEFAULT_IMAGE"]
