"""统一导出 ORM 模型。

``Base.metadata`` 恰好注册规范中的 24 张表；旧脚手架中没有物理表的模型
（agent_configs/tasks/approvals/events/memories）已全部移除。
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
