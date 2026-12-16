"""沙箱错误：带错误码的基建异常。

定义沙箱基建层的统一异常类型，携带错误码与消息，供上层映射为接口错误码：
1. SandboxError：Docker 不可用、镜像缺失、容器创建失败等基建异常。

核心流程：
1. 异常定义（SandboxError）
声明沙箱基建异常
继承 RuntimeError，表示 Docker 不可用、镜像缺失、容器创建失败等基建错误。

2. 异常初始化（SandboxError.__init__）
保存错误码与消息
调用父类初始化消息字符串，并把 code 与 message 保存为实例属性供上层映射。

3. 对外导出（__all__）
声明公开符号
通过 __all__ 只导出 SandboxError。
"""

from __future__ import annotations


# 沙箱基建异常（如 Docker 不可用、镜像缺失、容器创建失败等）
class SandboxError(RuntimeError):
    """沙箱基建异常（Docker 不可用、镜像缺失、容器创建失败等）。"""

    # 初始化异常，保存错误码与消息
    def __init__(self, code: str, message: str) -> None:
        super().__init__(str(message))
        self.code = str(code)
        self.message = str(message)


__all__ = ["SandboxError"]
