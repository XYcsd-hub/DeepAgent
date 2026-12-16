"""投诉数据结构：complaints 表。

24 表字段：complaint_no、customer_id、order_id、ticket_id、complaint_type、
complaint_content、severity、status、handler_id、resolution、resolved_at、
created_at、updated_at。旧字段 title/sentiment/analysis/solution 已移除，
分析结果只在接口响应中返回，不落库。

本模块定义投诉的创建/更新/输出模型，以及投诉分析、处理、跟踪和方案生成等接口模型。

核心流程：
1. 投诉创建与更新（ComplaintCreate / ComplaintUpdate）
接收投诉写入参数
ComplaintCreate 约束 complaint_content 非空、customer_id/order_id 大于 0，complaint_type 与 severity 可留空由系统识别；ComplaintUpdate 将分类、内容、严重程度、状态、handler_id 与 resolution 全部设为可选。

2. 投诉输出模型（ComplaintOut）
序列化 complaints 表记录
开启 from_attributes，输出 complaint_no、customer_id、order_id、ticket_id、complaint_type、severity、status、handler_id、resolution 与时间字段。

3. 分析结果模型（ComplaintAnalyzeResponse）
返回计算型分析结果
包含 complaint_type、category_label、sentiment、severity、suggestions、keywords、summary、confidence 与 llm_used 等字段，分析结果仅在响应中返回，不落库。

4. 处理与跟踪模型（ComplaintHandleRequest / ComplaintHandleResponse / ComplaintTrackingOut）
承载处理与跟踪接口
ComplaintHandleRequest 要求 resolution 非空并指定 status（默认 resolved）与 handler_id；ComplaintHandleResponse 返回处理结果；ComplaintTrackingOut 聚合投诉、关联工单、分配记录、日志与进度。

5. 处理方案模型（ComplaintSolutionResponse）
返回投诉处理方案
包含 complaint_id、complaint_no、solution、suggestions、knowledge_refs 与 generated_at，用于不落库的方案生成响应。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.ticket import TicketLogOut, TicketOut


# 创建投诉请求
class ComplaintCreate(BaseModel):
    """创建投诉请求。customer 角色会被强制覆盖为本人客户 ID。"""

    # 关联客户与订单主键
    customer_id: int | None = Field(None, gt=0)
    order_id: int | None = Field(None, gt=0)
    # 投诉分类，留空时由系统自动识别
    complaint_type: str | None = Field(None, max_length=50, description="分类，留空自动识别")
    complaint_content: str = Field(..., min_length=1)
    # 严重程度，留空时由系统自动判断
    severity: str | None = Field(None, max_length=20, description="严重程度，留空自动判断")
    status: str = Field("pending", max_length=30)


# 更新投诉请求
class ComplaintUpdate(BaseModel):
    """更新投诉请求。"""

    complaint_type: str | None = Field(None, max_length=50)
    complaint_content: str | None = None
    severity: str | None = Field(None, max_length=20)
    status: str | None = Field(None, max_length=30)
    handler_id: int | None = Field(None, gt=0)
    resolution: str | None = None


# 投诉输出
class ComplaintOut(BaseModel):
    """投诉输出模型。"""

    # 支持从 ORM 对象读取属性
    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_no: str
    customer_id: int
    order_id: int | None = None
    # 关联工单主键
    ticket_id: int | None = None
    complaint_type: str | None = None
    complaint_content: str
    severity: str | None = None
    status: str = "pending"
    # 处理人主键
    handler_id: int | None = None
    resolution: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


# 投诉分析结果
class ComplaintAnalyzeResponse(BaseModel):
    """投诉分析结果（计算值，不落库）。"""

    complaint_id: int
    complaint_no: str
    complaint_type: str
    # 分类的中文展示名称
    category_label: str
    # 情感倾向
    sentiment: str
    severity: str
    suggestions: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    summary: str = ""
    # 分析置信度
    confidence: float = 0.0
    # 是否调用了大模型分析
    llm_used: bool = False
    analyzed_at: datetime | None = None


# 投诉处理请求
class ComplaintHandleRequest(BaseModel):
    """投诉处理请求。"""

    resolution: str = Field(..., min_length=1, description="处理方案")
    status: str = Field("resolved", max_length=30, description="处理后状态")
    handler_id: int | None = Field(None, gt=0, description="处理人，留空取当前用户")


# 投诉处理结果
class ComplaintHandleResponse(BaseModel):
    """投诉处理结果。"""

    complaint_id: int
    complaint_no: str
    status: str
    resolution: str
    message: str = "投诉已处理"


# 投诉跟踪输出
class ComplaintTrackingOut(BaseModel):
    """投诉跟踪：投诉、关联工单、分配记录、处理日志与进度。"""

    complaint: ComplaintOut
    ticket: TicketOut | None = None
    assignments: list[dict] = Field(default_factory=list)
    logs: list[TicketLogOut] = Field(default_factory=list)
    progress: dict = Field(default_factory=dict)


# 投诉处理方案
class ComplaintSolutionResponse(BaseModel):
    """投诉处理方案（不落库）。"""

    complaint_id: int
    complaint_no: str
    solution: str
    suggestions: list[str] = Field(default_factory=list)
    knowledge_refs: list[dict] = Field(default_factory=list)
    generated_at: datetime | None = None
