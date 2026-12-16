"""统一导出 ORM 模型。

本包是 PostgreSQL ORM 模型汇总入口，统一导出规范中定义的全部 24 张表模型，
方便业务层从 ``app.database.postgres.models`` 一次性导入：

- 身份与权限：User、Role、Permission、UserRole、RolePermission。
- 客户：Customer、CustomerMembership。
- 订单与支付：Order、OrderItem、Payment。
- 物流与退款：Logistics、Refund。
- 工单与投诉：Ticket、TicketAssignment、TicketLog、Complaint。
- 知识库：KnowledgeCategory、KnowledgeDocument、KnowledgeChunk。
- 会话与消息：Conversation、Message。
- Agent 运行：AgentRun、AgentEvent、ToolExecutionLog。

``Base.metadata`` 恰好注册规范中的 24 张表；旧脚手架中没有物理表的模型
（agent_configs/tasks/approvals/events/memories）已全部移除。

核心流程：
1. 身份与权限模型导出（User / Role / Permission / UserRole / RolePermission）
汇总用户与 RBAC 模型
从各模型模块导入用户、角色、权限及两张关联表，统一对外暴露。

2. 业务领域模型导出（Customer / Order / Ticket / Knowledge / Conversation 等）
汇总业务实体模型
导出客户、会员、订单、明细、支付、物流、退款、工单、日志、投诉、知识库、会话与消息等模型。

3. 运行监控模型导出（AgentRun / AgentEvent / ToolExecutionLog）
汇总 Agent 运行模型
导出 Agent 运行记录、事件流与工具执行日志模型，并统一定义 __all__ 导出清单。

4. 元数据注册（Base.metadata）
保障规范表集合完整
所有模型导入后向 Base.metadata 注册恰好 24 张表，供 init_db 与 check_schema 校验使用。
"""

from app.database.postgres.models.agent import (
    AgentEvent,
    AgentRun,
    ToolExecutionLog,
)
from app.database.postgres.models.complaint import Complaint
from app.database.postgres.models.conversation import Conversation
from app.database.postgres.models.customer import Customer, CustomerMembership
from app.database.postgres.models.knowledge import (
    KnowledgeCategory,
    KnowledgeChunk,
    KnowledgeDocument,
)
from app.database.postgres.models.logistics import Logistics
from app.database.postgres.models.message import Message
from app.database.postgres.models.order import Order, OrderItem
from app.database.postgres.models.payment import Payment
from app.database.postgres.models.permission import (
    Permission,
    Role,
    RolePermission,
    UserRole,
)
from app.database.postgres.models.refund import Refund
from app.database.postgres.models.ticket import Ticket, TicketAssignment, TicketLog
from app.database.postgres.models.user import User

__all__ = [
    # 身份与权限
    "User",
    "Role",
    "Permission",
    "UserRole",
    "RolePermission",
    # 客户
    "Customer",
    "CustomerMembership",
    # 订单与支付
    "Order",
    "OrderItem",
    "Payment",
    # 物流
    "Logistics",
    # 退款
    "Refund",
    # 工单与投诉
    "Ticket",
    "TicketAssignment",
    "TicketLog",
    "Complaint",
    # 知识库
    "KnowledgeCategory",
    "KnowledgeDocument",
    "KnowledgeChunk",
    # 会话
    "Conversation",
    "Message",
    # Agent 运行
    "AgentRun",
    "AgentEvent",
    "ToolExecutionLog",
]
