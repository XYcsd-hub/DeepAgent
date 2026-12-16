"""
Deep Agent 核心层入口：按需导出主控 Agent（保持轻量导入）。
为 Deep Agent 核心层提供一个轻量级的主控 Agent 获取入口，通过延迟导入的方式获取主控 Agent 单例。

核心流程：
1. 延迟导入入口（get_supervisor_agent）
按需加载主控实现
函数被调用时才从 supervisor_agent 模块导入 get_supervisor_agent，避免模块加载期执行重型导入。

2. 单例获取（get_supervisor_agent）
返回主控 Agent 单例
转发调用主控模块的同名函数，在加锁保护下创建或复用 SupervisorAgent 全局实例并返回。

3. 导出约束（__all__）
控制公开接口
仅导出 get_supervisor_agent，保持包入口轻量且不暴露内部实现。
"""

#作用：启用延迟解析类型注解。
#可以避免部分类型注解在定义时就需要立即解析的问题，尤其适合存在复杂类型依赖的项目。
from __future__ import annotations

# Any 表示任意类型。
from typing import Any


#表示这个函数返回值可以是任意类型。
#这里没有直接指定 Agent 的具体类型，降低了模块之间的类型依赖。
def get_supervisor_agent() -> Any:
    """获取主控 Agent 单例（延迟导入，避免循环依赖与启动开销）。"""
    from app.agents.supervisor.supervisor_agent import get_supervisor_agent as _get

    return _get()
"""
为什么不在文件顶部导入？模块加载时就会执行导入。

延迟导入,只有调用函数时，才执行导入语句。

这样可以：
1. 减少模块初始化时的导入开销。
2. 降低模块之间的循环依赖风险。
3. 避免不需要主控 Agent 的模块提前加载它的实现。
注意：Python 会缓存已经导入的模块，后续调用通常不会重新加载模块。
"""

__all__ = ["get_supervisor_agent"]
