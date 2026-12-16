"""物流类工具包。

集中存放物流轨迹查询、物流异常分析与异常上报相关工具。
对外导出 ``analyze_logistics`` 物流状态分析工具。

核心流程：
1. 导入物流工具（analyze_logistics）
聚合子模块入口
从 analyze_logistics 模块导入同名工具函数并触发 @tool 装饰器注册。
其余物流轨迹查询与异常上报工具由 app.tools 入口统一导入。

2. 导出对外工具（__all__）
明确包接口
通过 __all__ 仅暴露 analyze_logistics 工具函数。
供上层工具注册入口按需引用。
"""

from app.tools.logistics.analyze_logistics import analyze_logistics

__all__ = ["analyze_logistics"]
