"""
全局常量与状态定义模块（数据库中以字符串保存，便于扩展与迁移）。
统一管理整个系统中会反复使用的角色、状态、事件类型、记忆类型和生命周期状态，避免不同模块重复定义和使用不一致的字符串。

核心流程：
1. 角色与用户状态定义（Roles / UserStatus）
统一身份与账号状态
Roles 定义管理员、主管、客服、工单处理人员、客户及 ALL/STAFF 集合；UserStatus 定义启用与禁用整数状态。

2. 业务状态定义（OrderStatus / TicketStatus / TicketPriority / RefundStatus / TaskStatus）
统一业务流转状态
以字符串常量枚举订单、工单、工单优先级、退款与任务状态，并提供 ALL 或 TERMINAL 集合用于校验和流转判断。

3. 事件与记忆类型定义（EventType / MemoryScope）
统一事件和记忆标识
EventType 定义任务、Agent、工具、审批、消息、物流告警等事件名；MemoryScope 定义短期、摘要、长期和画像记忆范围。

4. 生命周期与分页常量（LifecycleState / DEFAULT_PAGE_SIZE / MAX_PAGE_SIZE）
统一生命周期与分页约束
LifecycleState 定义组件从创建到销毁的状态；分页常量提供默认每页 10 条、最大 200 条，供依赖与接口校验引用。
"""

from __future__ import annotations

#用户角色定义
class Roles:
    ADMIN = "admin"
    SUPERVISOR = "supervisor"
    AGENT = "agent"
    TICKET_HANDLER = "ticket_handler"
    CUSTOMER = "customer"

    ALL = (ADMIN, SUPERVISOR, AGENT, TICKET_HANDLER, CUSTOMER)
    STAFF = (ADMIN, SUPERVISOR, AGENT, TICKET_HANDLER)


#用户状态定义
class UserStatus:
    """users.status 使用整数：1 启用，0 禁用。"""

    DISABLED = 0
    ACTIVE = 1


#订单状态定义
class OrderStatus:
    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    REFUNDING = "refunding"
    REFUNDED = "refunded"

    ALL = (
        PENDING_PAYMENT,
        PAID,
        SHIPPED,
        DELIVERED,
        COMPLETED,
        CANCELLED,
        REFUNDING,
        REFUNDED,
    )


#工单状态定义
class TicketStatus:
    OPEN = "open"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    PENDING_CUSTOMER = "pending_customer"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    CLOSED = "closed"

    ALL = (
        OPEN,
        ASSIGNED,
        IN_PROGRESS,
        PENDING_CUSTOMER,
        ESCALATED,
        RESOLVED,
        CLOSED,
    )


#工单优先级定义
class TicketPriority:
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"

    ALL = (LOW, NORMAL, HIGH, URGENT)


#退款状态定义
class RefundStatus:
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"

    ALL = (PENDING, APPROVED, REJECTED, PROCESSING, SUCCEEDED, FAILED)


#任务状态定义
class TaskStatus:
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    WAITING_APPROVAL = "waiting_approval"

    TERMINAL = (SUCCEEDED, FAILED, CANCELLED)


#事件类型定义
class EventType:
    TASK_CREATED = "task.created"
    TASK_STARTED = "task.started"
    TASK_PROGRESS = "task.progress"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"
    AGENT_THINKING = "agent.thinking"
    AGENT_MESSAGE = "agent.message"
    TOOL_CALL = "tool.call"
    TOOL_RESULT = "tool.result"
    APPROVAL_REQUIRED = "approval.required"
    APPROVAL_DECIDED = "approval.decided"
    MESSAGE_CREATED = "message.created"
    LOGISTICS_ALERT = "logistics.alert"
    SYSTEM = "system.event"


#记忆类型定义
class MemoryScope:
    SHORT_TERM = "short_term"
    SUMMARY = "summary"
    LONG_TERM = "long_term"
    PROFILE = "profile"

    ALL = (SHORT_TERM, SUMMARY, LONG_TERM, PROFILE)


#生命周期状态定义
class LifecycleState:
    CREATED = "created"
    INITIALIZING = "initializing"
    READY = "ready"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"
    DESTROYED = "destroyed"

#分页定义
DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 200
