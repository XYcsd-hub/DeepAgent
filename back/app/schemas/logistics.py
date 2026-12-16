"""物流数据结构：logistics 表。

24 表结构：
- 运单号使用 logistics_no；
- 物流状态使用 shipping_status；
- 轨迹、当前位置、异常标记、预计送达等放在 tracking_info（JSONB）。

本模块定义物流单的创建/更新/输出模型，以及物流轨迹查询、异常上报与分析模型。

核心流程：
1. 物流单创建与更新（LogisticsCreate / LogisticsUpdate）
接收物流写入参数
LogisticsCreate 要求 order_id 大于 0，可指定 logistics_no、carrier、shipping_status（默认 pending）、shipping_address、发货/签收时间与 tracking_info；LogisticsUpdate 将上述可修改字段设为可选。

2. 物流单输出（LogisticsOut）
序列化 logistics 表
开启 from_attributes，输出 id、order_id、logistics_no、carrier、shipping_status、shipping_address、shipped_at、delivered_at、tracking_info 与时间字段。

3. 轨迹查询结果（TrackingResponse）
返回运单轨迹
在物流基础字段之上补充 order_no、由 tracking_info 派生的 events、is_abnormal、current_location 与 estimated_delivery_at。

4. 异常上报（ReportIssueRequest / ReportIssueResponse）
承载物流异常上报
请求约束 description 非空（1~500 字符），可指定 issue_type（默认 other）、location 与 occurred_at；响应返回 logistics_id、logistics_no、is_abnormal、shipping_status、events、tracking_info 与提示 message。

5. 状态分析结果（LogisticsAnalysisOut）
返回计算型分析
包含物流标识、shipping_status、analysis 字典、suggestions、knowledge_refs、knowledge_used 与 generated_at，不落库。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# 创建物流单请求
class LogisticsCreate(BaseModel):
    """创建物流单请求（内部/工具使用）。"""

    # 运单号，留空由服务生成
    logistics_no: str | None = Field(None, max_length=50)
    order_id: int = Field(..., gt=0)
    # 承运商
    carrier: str | None = Field(None, max_length=100)
    # 物流状态：pending/shipped/delivered 等
    shipping_status: str = Field("pending", max_length=30)
    shipping_address: str | None = Field(None, max_length=255)
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    # 轨迹、当前位置、异常标记等 JSON 信息
    tracking_info: dict[str, Any] | None = None


# 更新物流单请求
class LogisticsUpdate(BaseModel):
    """更新物流单请求。"""

    carrier: str | None = Field(None, max_length=100)
    shipping_status: str | None = Field(None, max_length=30)
    shipping_address: str | None = Field(None, max_length=255)
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    tracking_info: dict[str, Any] | None = None


# 物流单输出
class LogisticsOut(BaseModel):
    """物流单输出模型。"""

    # 支持从 ORM 对象读取属性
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


# 物流轨迹查询结果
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
    # 是否异常件
    is_abnormal: bool = False
    current_location: str | None = None
    estimated_delivery_at: datetime | None = None


# 上报物流异常请求
class ReportIssueRequest(BaseModel):
    """上报物流异常请求。"""

    issue_type: str = Field("other", max_length=64, description="异常类型，如 delay/lost/damaged")
    description: str = Field(..., min_length=1, max_length=500, description="异常描述")
    location: str | None = Field(None, max_length=255, description="发生地点")
    occurred_at: datetime | None = Field(None, description="发生时间，留空取当前时间")


# 物流异常上报结果
class ReportIssueResponse(BaseModel):
    """物流异常上报结果。"""

    logistics_id: int
    logistics_no: str
    is_abnormal: bool
    shipping_status: str
    events: list[dict[str, Any]] = Field(default_factory=list)
    tracking_info: dict[str, Any] = Field(default_factory=dict)
    message: str = "物流异常已上报"


# 物流状态分析结果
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
