"""工具管理子包：工具注册、加载、执行与统一管理。

对外汇总工具管理相关的核心能力：
1. 工具定义与注册：ToolSpec、@tool 装饰器与全局 ToolRegistry。
2. 工具加载：ToolLoader 导入 app.tools 下的业务工具并自动注册。
3. 工具执行：ToolManager 统筹权限校验、审批与执行，返回标准结果。
4. 结果构造：success_result / error_result 统一成功与失败返回结构。

核心流程：
1. 导出工具定义（ToolSpec / tool）
提供工具描述与注册装饰器
从 tool_schema 导入 ToolSpec 数据类与 @tool 装饰器，供业务工具声明元数据并自动注册。

2. 导出注册与加载（ToolRegistry / ToolLoader）
提供工具注册表与加载入口
从 tool_registry、tool_loader 导入注册表类及单例、加载器类及单例、load_tools 与 ensure_tools_loaded 函数。

3. 导出执行与结果（ToolManager / success_result / error_result）
提供工具调用与结果构造入口
从 tool_manager 导入统一管理器类与单例，从 tool_result 导入成功与失败结果构造函数。

4. 声明公开符号（__all__）
限定包对外导出内容
通过 __all__ 列出本包公开导出的工具结构、注册表、加载器、管理器与结果函数名称。
"""

from app.harness.tool_manager.tool_loader import (
    ToolLoader,
    ensure_tools_loaded,
    load_tools,
    tool_loader,
)
from app.harness.tool_manager.tool_manager import ToolManager, tool_manager
from app.harness.tool_manager.tool_registry import ToolRegistry, tool_registry
from app.harness.tool_manager.tool_result import error_result, success_result
from app.harness.tool_manager.tool_schema import ToolSpec, tool

__all__ = [
    "ToolSpec",
    "tool",
    "ToolRegistry",
    "tool_registry",
    "ToolLoader",
    "tool_loader",
    "load_tools",
    "ensure_tools_loaded",
    "ToolManager",
    "tool_manager",
    "success_result",
    "error_result",
]
