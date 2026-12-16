"""服务层包：集中存放业务逻辑服务模块。

各服务类接收数据库 Session，负责领域数据的查询、校验与持久化，
如认证、客户、订单、物流、退款、投诉、知识库与工单分类等业务。

核心流程：
1. 认证与用户服务（AuthService / UserService）
账号体系支撑
统一封装注册登录、JWT 签发、后台用户管理与角色关联维护等账号相关业务。

2. 交易与售后主链路（OrderService / Payment / RefundService / AfterSalesService）
订单交易闭环
订单服务负责查询、创建与取消订单，退款服务负责资格判断与审核，售后服务聚合多表信息输出处理建议。

3. 客服协同服务（ChatService / TicketService / HandoffService / KnowledgeService）
客户服务协同
对话服务承载智能客服会话，工单服务管理工单流转与日志，转人工服务复用或创建工单，知识库服务维护文档与分块。

4. 平台支撑服务（MonitorService / PermissionService / IdempotencyStore / RunService）
公共能力支撑
监控服务聚合 Harness 与平台数据，权限服务维护 RBAC 角色权限，幂等存储与运行记录服务为接口执行提供基础保障。
"""
