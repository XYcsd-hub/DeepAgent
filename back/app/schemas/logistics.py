"""物流数据结构：logistics 表。

24 表结构：
- 运单号使用 logistics_no；
- 物流状态使用 shipping_status；
- 轨迹、当前位置、异常标记、预计送达等放在 tracking_info（JSONB）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LogisticsCreate(BaseModel):
    """创建物流单请求（内部/工具使用）。"""

    logistics_no: str | None = Field(None, max_length=50)
    order_id: int = Field(..., gt=0)
    carrier: str | None = Field(None, max_length=100)
    shipping_status: str = Field("pending", max_length=30)
    shipping_address: str | None = Field(None, max_length=255)
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    tracking_info: dict[str, Any] | None = None


class LogisticsUpdate(BaseModel):
    """更新物流单请求。"""

    carrier: str | None = Field(None, max_length=100)
    shipping_status: str | None = Field(None, max_length=30)
    shipping_address: str | None = Field(None, max_length=255)
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    tracking_info: dict[str, Any] | None = None


class LogisticsOut(BaseModel):
    """物流单输出模型。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    logistics_no: str
    carrier: str | None = None
    shipping_status: str = "pending"
    shipping_address: str | None = None
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    tracking_info: dict[str, Any] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TrackingResponse(BaseModel):
    """按运单号/订单号查询物流轨迹的结果。"""

    logistics_id: int
    logistics_no: str
    order_id: int
    order_no: str | None = None
    carrier: str | None = None
    shipping_status: str = "pending"
    shipping_address: str | None = None
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    tracking_info: dict[str, Any] = Field(default_factory=dict)
    # 从 tracking_info 派生的常用字段
    events: list[dict[str, Any]] = Field(default_factory=list)
    is_abnormal: bool = False
    current_location: str | None = None
    estimated_delivery_at: datetime | None = None


class ReportIssueRequest(BaseModel):
    """上报物流异常请求。"""

    issue_type: str = Field("other", max_length=64, description="异常类型，如 delay/lost/damaged")
    description: str = Field(..., min_length=1, max_length=500, description="异常描述")
    location: str | None = Field(None, max_length=255, description="发生地点")
    occurred_at: datetime | None = Field(None, description="发生时间，留空取当前时间")


class ReportIssueResponse(BaseModel):
    """物流异常上报结果。"""

    logistics_id: int
    logistics_no: str
    is_abnormal: bool
    shipping_status: str
    events: list[dict[str, Any]] = Field(default_factory=list)
    tracking_info: dict[str, Any] = Field(default_factory=dict)
    message: str = "物流异常已上报"


class LogisticsAnalysisOut(BaseModel):
    """物流状态分析结果（计算值，不落库）。"""

    logistics_id: int
    logistics_no: str
    order_id: int
    shipping_status: str = "pending"
    analysis: dict[str, Any] = Field(default_factory=dict)
    suggestions: list[str] = Field(default_factory=list)
    knowledge_refs: list[dict[str, Any]] = Field(default_factory=list)
    knowledge_used: bool = False
    generated_at: datetime | None = None
