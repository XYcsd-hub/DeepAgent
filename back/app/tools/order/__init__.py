"""订单类工具包。

集中存放订单查询与变更相关工具：
1. 查询订单详情（只读）。
2. 修改未发货订单的收货地址或备注（写操作，需 order:write 权限）。
3. 取消未发货订单（写操作，需 order:write 权限）。

核心流程：
1. 组织订单工具子模块说明（__init__）
声明包职责
集中说明订单查询、修改与取消三类工具。
各具体工具由对应子模块实现并在 app.tools 入口统一导入注册。

2. 权限与读写划分（get_order / modify_order / cancel_order）
区分读写风险
查询类工具声明只读权限。
modify_order 与 cancel_order 声明 order:write 写权限与高风险级别。
"""
