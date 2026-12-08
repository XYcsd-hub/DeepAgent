"""工单数据结构：tickets / ticket_assignments / ticket_logs。

24 表字段：ticket_no、customer_id、order_id、conversation_id、title、
description、ticket_type、priority、status、source、assignee_id、created_by、
resolved_at、closed_at、created_at、updated_at。
旧字段 category/creator_id/tags/sla_due_at 已移除；分配与状态变更记录写入
ticket_assignments / ticket_logs。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import TicketPriority, TicketStatus


class TicketCreate(BaseModel):
    """创建工单请求。支持手动创建，以及从投诉/会话来源创建。"""

    title: str | None = Field(None, max_length=200, description="标题，来源为投诉时可留空")
    description: str | None = Field(None, description="描述，来源为投诉时可留空")
    ticket_type: str = Field("other", max_length=50)
    priority: str | None = Field(None, description="优先级，留空按来源/严重程度推断")
    status: str = Field(TicketStatus.OPEN, max_length=30)
    source: str = Field("manual", max_length=30, description="来源: manual/complaint/chat")
    customer_id: int | None = Field(None, gt=0)
    order_id: int | None = Field(None, gt=0)
    conversation_id: int | None = Field(None, gt=0)
    assignee_id: int | None = Field(None, gt=0)
    complaint_id: int | None = Field(None, gt=0, description="从投诉创建时的投诉 ID")

    @field_validator("priority")
    @classmethod
    def _check_priority(cls, value: str | None) -> str | None:
        if value is not None and value not in TicketPriority.ALL:
            raise ValueError(f"优先级不合法，可选: {', '.join(TicketPriority.ALL)}")
        return value

    @field_validator("status")
    @classmethod
    def _check_status(cls, value: str) -> str:
        if value not in TicketStatus.ALL:
            raise ValueError(f"工单状态不合法，可选: {', '.join(TicketStatus.ALL)}")
        return value


class TicketUpdate(BaseModel):
    """更新工单请求（关闭后不可修改）。"""

    title: str | None = Field(None, max_length=200)
    description: str | None = None
    ticket_type: str | None = Field(None, max_length=50)
    priority: str | None = None
    status: str | None = None
    assignee_id: int | None = Field(None, gt=0)

    @field_validator("priority")
    @classmethod
    def _check_priority(cls, value: str | None) -> str | None:
        if value is not None and value not in TicketPriority.ALL:
            raise ValueError(f"优先级不合法，可选: {', '.join(TicketPriority.ALL)}")
        return value

    @field_validator("status")
    @classmethod
    def _check_status(cls, value: str | None) -> str | None:
        if value is not None and value not in TicketStatus.ALL:
            raise ValueError(f"工单状态不合法，可选: {', '.join(TicketStatus.ALL)}")
        return value


class TicketOut(BaseModel):
    """工单输出模型。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_no: str
    customer_id: int
    order_id: int | None = None
    conversation_id: int | None = None
    title: str
    description: str | None = None
    ticket_type: str | None = None
    priority: str = "normal"
    status: str = "open"
    source: str | None = None
    assignee_id: int | None = None
    created_by: int | None = None
    resolved_at: datetime | None = None
    closed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TicketAssignRequest(BaseModel):
    """分配工单请求。"""

    assignee_id: int = Field(..., gt=0, description="受理人用户 ID")
    assign_reason: str | None = Field(None, max_length=500, description="分配原因")


class TicketStatusRequest(BaseModel):
    """工单状态流转请求。"""

    status: str = Field(..., description="目标状态")
    remark: str | None = Field(None, max_length=500)

    @field_validator("status")
    @classmethod
    def _check_status(cls, value: str) -> str:
        if value not in TicketStatus.ALL:
            raise ValueError(f"工单状态不合法，可选: {', '.join(TicketStatus.ALL)}")
        return value


class TicketEscalateRequest(BaseModel):
    """升级工单请求。"""

    reason: str = Field(..., min_length=1, max_length=500)
    assignee_id: int | None = Field(None, gt=0, description="转交受理人，可留空")
    priority: str | None = Field(None, description="升级后优先级，最低 high")

    @field_validator("priority")
    @classmethod
    def _check_priority(cls, value: str | None) -> str | None:
        if value is not None and value not in TicketPriority.ALL:
            raise ValueError(f"优先级不合法，可选: {', '.join(TicketPriority.ALL)}")
        return value


class TicketLogCreate(BaseModel):
    """追加工单处理记录请求。"""

    operation_content: str = Field(..., min_length=1, max_length=2000)
    operation_type: str = Field("note", max_length=50)


class TicketLogOut(BaseModel):
    """工单处理日志输出。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    operator_id: int | None = None
    operation_type: str
    old_status: str | None = None
    new_status: str | None = None
    operation_content: str | None = None
    created_at: datetime | None = None


class TicketClassifyResponse(BaseModel):
    """工单分类结果。"""

    ticket_id: int
    ticket_no: str
    ticket_type: str
    priority: str
    confidence: float = 0.0
    matched_keywords: list[str] = Field(default_factory=list)


class TicketCloseRequest(BaseModel):
    """关闭工单请求。"""

    resolution: str | None = Field(None, max_length=1000, description="处理结论")
    remark: str | None = Field(None, max_length=500)


class TicketActionResponse(BaseModel):
    """工单操作（分配/流转/关闭）结果。"""

    ticket_id: int
    ticket_no: str
    status: str
    assignee_id: int | None = None
    message: str = "操作成功"


class TicketStatsOut(BaseModel):
    """工单统计概览。"""

    total: int = 0
    by_status: dict[str, int] = Field(default_factory=dict)
    by_priority: dict[str, int] = Field(default_factory=dict)
    today_created: int = 0
    avg_handling_hours: float = 0
    open_count: int = 0
    closed_count: int = 0
