"""Agent 沙箱子系统：在一次性 Docker 容器中隔离执行 Python 代码。

对外暴露沙箱的配置与结果数据结构：
1. SandboxConfig / SandboxConfigError：沙箱运行配置与配置校验异常。
2. SandboxResult / truncate_output：执行结果结构与输出截断工具。

核心流程：
1. 配置导出（SandboxConfig / SandboxConfigError）
导出沙箱运行配置
从 sandbox_config 导入配置数据类与配置校验异常。

2. 结果导出（SandboxResult / truncate_output）
导出执行结果结构
从 sandbox_result 导入结果数据类与输出截断函数。

3. 公开符号声明（__all__）
声明对外接口
通过 __all__ 指定 SandboxConfig、SandboxConfigError、SandboxResult 与 truncate_output 四个导出符号。
"""

from app.harness.sandbox.sandbox_config import SandboxConfig, SandboxConfigError
from app.harness.sandbox.sandbox_result import SandboxResult, truncate_output

__all__ = [
    "SandboxConfig",
    "SandboxConfigError",
    "SandboxResult",
    "truncate_output",
]
