"""工具：查询投诉跟踪进度（只读，需权限 complaint:read）。

按投诉编号查询投诉关联工单的处理进度、分配记录与最新处理日志。
输入投诉编号，输出跟踪信息字典（由 ``ComplaintService.get_tracking`` 组装）。

核心流程：
1. 参数与权限校验（@tool / get_complaint_tracking）
校验必填单号
装饰器声明 complaint_no 为必填参数，并设置 complaint:read 权限与低风险。
由参数校验与权限层拦截非法调用。

2. 数据库访问（session_scope）
获取事务会话
通过 session_scope 打开数据库事务上下文。
为投诉服务提供查询会话。

3. 查询投诉与跟踪（ComplaintService.get_complaint_by_no / get_tracking）
组装跟踪信息
先按投诉编号取出投诉记录，再调用 get_tracking 查询关联工单进度、分配记录与日志。
由服务层汇总跟踪数据模型。

4. 返回标准结果（get_complaint_tracking）
输出 JSON 字典
调用 tracking.model_dump(mode="json") 转为 JSON 兼容字典。
返回处理进度、分配记录与最新处理日志。
"""

from __future__ import annotations

from app.database.postgres.connection import session_scope
from app.harness.tool_manager.tool_schema import tool
from app.services.complaint_service import ComplaintService


# 查询投诉跟踪进度工具
@tool(
    name="get_complaint_tracking",
    description="查询投诉关联工单的处理进度、分配记录与最新处理日志",
    parameters={
        "type": "object",
        "properties": {
            "complaint_no": {"type": "string", "description": "投诉编号"},
        },
        "required": ["complaint_no"],
        "additionalProperties": False,
    },
    permission="complaint:read",
    risk_level="low",
    tags=["complaint", "read", "tracking"],
)
def get_complaint_tracking(complaint_no: str) -> dict:
    """按投诉编号返回跟踪信息。

    参数：
        complaint_no：投诉编号（必填）。
    返回包含投诉处理进度、分配记录与最新处理日志的字典。
    """
    # 在数据库会话中查询投诉及其关联跟踪信息
    with session_scope() as session:
        service = ComplaintService(session)
        # 先按投诉编号取出投诉记录，再查询对应跟踪信息
        complaint = service.get_complaint_by_no(complaint_no)
        tracking = service.get_tracking(complaint.id)
        return tracking.model_dump(mode="json")


__all__ = ["get_complaint_tracking"]
