"""工单类工具包。

集中存放工单生命周期相关工具：
1. 创建、分配、升级、更新、关闭工单。
2. 均属于写操作，需要 ticket:write 权限。

核心流程：
1. 工单生命周期工具（create_ticket / assign_ticket / escalate_ticket / update_ticket / close_ticket）
提供工单操作入口
集中提供工单创建、分配、升级、更新与关闭工具模块，覆盖工单全生命周期。

2. 工具注册（@tool）
声明工具元信息
各模块工具函数通过 @tool 装饰器声明名称、参数与权限（多数为 ticket:write，创建为 ticket:create）及风险等级。

3. 统一调度（ToolManager）
权限与审批接入
工具由 ToolManager 统一校验权限、执行高风险审批并返回标准工具结果。
"""
