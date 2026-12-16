"""工具：创建投诉（写操作，中风险，需权限 complaint:create）。

使用 ``ComplaintService`` 在数据库中登记客户投诉，支持自动识别投诉分类与
判断严重程度。输入客户ID、投诉内容及可选订单ID、投诉分类；
输出投诉编号、分类、严重程度与当前状态。

核心流程：
1. 参数与权限校验（@tool / create_complaint）
校验必填入参
装饰器声明 required 为 customer_id 与 complaint_content，并设置 complaint:create 权限与中风险。
由参数校验与权限层拦截非法调用。

2. 数据库访问（session_scope）
获取事务会话
通过 session_scope 打开数据库事务上下文，异常时自动回滚。
为后续投诉服务写入提供数据库会话。

3. 创建投诉记录（ComplaintService.create_complaint / ComplaintCreate）
业务入库
将入参封装为 ComplaintCreate 并调用投诉服务完成分类、严重程度判断与入库。
由服务层生成投诉编号并写入 complaints 表。

4. 返回标准结果（create_complaint）
返回关键字段
从新建的 ORM 对象读取 complaint_id、complaint_no、complaint_type、severity 与 status。
返回可 JSON 序列化的字典供主控 Agent 使用。
"""

from __future__ import annotations

from app.database.postgres.connection import session_scope
from app.harness.tool_manager.tool_schema import tool
from app.schemas.complaint import ComplaintCreate
from app.services.complaint_service import ComplaintService


# 创建投诉工具
@tool(
    name="create_complaint",
    description="为客户创建投诉记录：登记诉求并自动分类、判断严重程度",
    parameters={
        "type": "object",
        "properties": {
            "customer_id": {"type": "integer", "description": "客户 ID（由会话上下文提供）"},
            "complaint_content": {"type": "string", "description": "投诉内容"},
            "order_id": {"type": "integer", "description": "关联订单 ID，可选"},
            "complaint_type": {
                "type": "string",
                "description": "投诉分类，留空自动识别",
            },
        },
        "required": ["customer_id", "complaint_content"],
        "additionalProperties": False,
    },
    permission="complaint:create",
    risk_level="medium",
    tags=["complaint", "write", "create"],
)
def create_complaint(
    customer_id: int,
    complaint_content: str,
    order_id: int | None = None,
    complaint_type: str | None = None,
) -> dict:
    """创建投诉并返回编号、分类与严重程度。

    参数：
        customer_id：客户ID（必填）。
        complaint_content：投诉内容（必填）。
        order_id：关联订单ID（可选）。
        complaint_type：投诉分类（可选，留空自动识别）。
    返回投诉ID、投诉编号、分类、严重程度与状态的字典。
    """
    # 在数据库会话中创建投诉记录
    with session_scope() as session:
        # 通过投诉服务完成分类与严重程度判断并入库
        complaint = ComplaintService(session).create_complaint(
            ComplaintCreate(
                customer_id=customer_id,
                complaint_content=complaint_content,
                order_id=order_id,
                complaint_type=complaint_type,
            )
        )
        # 返回新建投诉的关键信息
        return {
            "complaint_id": complaint.id,
            "complaint_no": complaint.complaint_no,
            "complaint_type": complaint.complaint_type,
            "severity": complaint.severity,
            "status": complaint.status,
        }


__all__ = ["create_complaint"]
