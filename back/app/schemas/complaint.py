"""投诉数据结构：complaints 表。

24 表字段：complaint_no、customer_id、order_id、ticket_id、complaint_type、
complaint_content、severity、status、handler_id、resolution、resolved_at、
created_at、updated_at。旧字段 title/sentiment/analysis/solution 已移除，
分析结果只在接口响应中返回，不落库。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.ticket import TicketLogOut, TicketOut


class ComplaintCreate(BaseModel):
    """创建投诉请求。customer 角色会被强制覆盖为本人客户 ID。"""

    customer_id: int | None = Field(None, gt=0)
    order_id: int | None = Field(None, gt=0)
    complaint_type: str | None = Field(None, max_length=50, description="分类，留空自动识别")
    complaint_content: str = Field(..., min_length=1)
    severity: str | None = Field(None, max_length=20, description="严重程度，留空自动判断")
    status: str = Field("pending", max_length=30)


class ComplaintUpdate(BaseModel):
    """更新投诉请求。"""

    complaint_type: str | None = Field(None, max_length=50)
    complaint_content: str | None = None
    severity: str | None = Field(None, max_length=20)
    status: str | None = Field(None, max_length=30)
    handler_id: int | None = Field(None, gt=0)
    resolution: str | None = None


class ComplaintOut(BaseModel):
    """投诉输出模型。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_no: str
    customer_id: int
    order_id: int | None = None
    ticket_id: int | None = None
    complaint_type: str | None = None
    complaint_content: str
    severity: str | None = None
    status: str = "pending"
    handler_id: int | None = None
    resolution: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ComplaintAnalyzeResponse(BaseModel):
    """投诉分析结果（计算值，不落库）。"""

    complaint_id: int
    complaint_no: str
    complaint_type: str
    category_label: str
    sentiment: str
    severity: str
    suggestions: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    summary: str = ""
    confidence: float = 0.0
    llm_used: bool = False
    analyzed_at: datetime | None = None


class ComplaintHandleRequest(BaseModel):
    """投诉处理请求。"""

    resolution: str = Field(..., min_length=1, description="处理方案")
    status: str = Field("resolved", max_length=30, description="处理后状态")
    handler_id: int | None = Field(None, gt=0, description="处理人，留空取当前用户")


class ComplaintHandleResponse(BaseModel):
    """投诉处理结果。"""

    complaint_id: int
    complaint_no: str
    status: str
    resolution: str
    message: str = "投诉已处理"


class ComplaintTrackingOut(BaseModel):
    """投诉跟踪：投诉、关联工单、分配记录、处理日志与进度。"""

    complaint: ComplaintOut
    ticket: TicketOut | None = None
    assignments: list[dict] = Field(default_factory=list)
    logs: list[TicketLogOut] = Field(default_factory=list)
    progress: dict = Field(default_factory=dict)


class ComplaintSolutionResponse(BaseModel):
    """投诉处理方案（不落库）。"""

    complaint_id: int
    complaint_no: str
    solution: str
    suggestions: list[str] = Field(default_factory=list)
    knowledge_refs: list[dict] = Field(default_factory=list)
    generated_at: datetime | None = None
