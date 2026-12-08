"""全局常量与枚举取值（数据库中以字符串保存，便于扩展与迁移）。"""

from __future__ import annotations


class Roles:
    ADMIN = "admin"
    SUPERVISOR = "supervisor"
    AGENT = "agent"
    TICKET_HANDLER = "ticket_handler"
    CUSTOMER = "customer"

    ALL = (ADMIN, SUPERVISOR, AGENT, TICKET_HANDLER, CUSTOMER)
    STAFF = (ADMIN, SUPERVISOR, AGENT, TICKET_HANDLER)


class UserStatus:
    """users.status 使用整数：1 启用，0 禁用。"""

    DISABLED = 0
    ACTIVE = 1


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


class TicketPriority:
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"

    ALL = (LOW, NORMAL, HIGH, URGENT)


class RefundStatus:
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"

    ALL = (PENDING, APPROVED, REJECTED, PROCESSING, SUCCEEDED, FAILED)


class TaskStatus:
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    WAITING_APPROVAL = "waiting_approval"

    TERMINAL = (SUCCEEDED, FAILED, CANCELLED)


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


class MemoryScope:
    SHORT_TERM = "short_term"
    SUMMARY = "summary"
    LONG_TERM = "long_term"
    PROFILE = "profile"

    ALL = (SHORT_TERM, SUMMARY, LONG_TERM, PROFILE)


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


DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 200
