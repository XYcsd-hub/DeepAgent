"""客户类工具包。

集中存放与客户资料、会员信息相关的工具：
1. 查询客户基本资料、会员信息、累计消费与最近订单。
2. 查询客户会员等级与权益。
3. 修改客户资料（写操作，需 customer:write 权限）。

核心流程：
1. 组织客户工具子模块说明（__init__）
声明包职责
集中说明客户资料、会员信息与资料修改三类工具。
各具体工具由对应子模块实现并在 app.tools 入口统一导入注册。

2. 权限与读写划分（get_customer_info / get_membership / update_customer_info）
区分读写风险
查询类工具声明 customer:read 只读权限。
修改类工具 update_customer_info 声明 customer:write 写权限与高风险级别。
"""
