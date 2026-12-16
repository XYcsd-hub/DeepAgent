"""沙箱类工具包。

集中存放代码执行与工作区文件操作相关工具：
1. 一次性隔离容器执行 Python 代码（python_execute）。
2. 会话工作区容器执行 Python 代码（python_workspace_exec）。
3. 会话工作区文件写入、读取与目录列举。
4. 沙箱结果转换辅助函数（_result）。

核心流程：
1. 工具模块组织（python_execute / python_workspace_exec）
划分执行类工具
提供一次性容器执行与会话工作区容器执行两类 Python 代码工具模块。

2. 工作区文件工具（sandbox_file_list / sandbox_file_read / sandbox_file_write）
提供文件操作
提供会话工作区文件列举、读取与写入工具，均需 sandbox:workspace 权限。

3. 结果转换辅助（_result.to_tool_result）
统一结果结构
各沙箱工具复用 to_tool_result 将 SandboxResult 转为标准工具结果字典。
"""
