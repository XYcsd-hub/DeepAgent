"""沙箱错误：带错误码的基建异常。"""

from __future__ import annotations


class SandboxError(RuntimeError):
    """沙箱基建异常（Docker 不可用、镜像缺失、容器创建失败等）。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(str(message))
        self.code = str(code)
        self.message = str(message)


__all__ = ["SandboxError"]
