"""工具：售后问题分析（只读，需权限 refund:read）。

综合订单状态、退款资格、物流信息与历史退款/投诉，给出售后处理建议与下一步动作。
输入订单号及可选的客户问题描述、拟退款原因；输出结构化售后分析结果。
需要从数据库读取订单与售后数据。

核心流程：
1. 参数校验（analyze_after_sales）
确认必填订单号
由 @tool 参数定义与 ToolManager 校验 order_no 必填，同时校验 refund:read 权限。

2. 数据库访问（session_scope / OrderService）
查询订单
在数据库会话中调用 OrderService(session).get_order_by_no 按订单号查询订单，不存在时抛出 NotFoundError。

3. 业务分析（AfterSalesService.analyze）
综合售后数据
调用 AfterSalesService(session).analyze 综合订单状态、退款资格、物流与历史退款/投诉，生成处理建议与下一步动作。

4. 结果返回（analyze_after_sales）
输出标准结果
将分析结果模型通过 model_dump(mode="json") 转为 JSON 兼容字典返回。
"""

from __future__ import annotations

from app.core.exceptions import NotFoundError
from app.database.postgres.connection import session_scope
from app.harness.tool_manager.tool_schema import tool
from app.services.after_sales_service import AfterSalesService
from app.services.order_service import OrderService


# 售后问题分析工具
@tool(
    name="analyze_after_sales",
    description=(
        "售后问题分析：整合订单状态、退款资格、物流与历史退款/投诉，"
        "给出处理建议与下一步动作"
    ),
    parameters={
        "type": "object",
        "properties": {
            "order_no": {"type": "string", "description": "订单号"},
            "description": {"type": "string", "description": "客户问题描述，可选"},
            "refund_reason": {"type": "string", "description": "拟退款原因，可选"},
        },
        "required": ["order_no"],
        "additionalProperties": False,
    },
    permission="refund:read",
    risk_level="low",
    tags=["refund", "read", "after_sales", "analysis"],
)
def analyze_after_sales(
    order_no: str,
    description: str | None = None,
    refund_reason: str | None = None,
) -> dict:
    """按订单号分析售后问题。

    参数：
        order_no：订单号（必填）。
        description：客户问题描述（可选）。
        refund_reason：拟退款原因（可选）。
    返回包含处理建议与下一步动作的售后分析结果字典。
    """
    with session_scope() as session:
        # 按订单号查询订单，不存在时抛出未找到异常
        order = OrderService(session).get_order_by_no(order_no)
        if order is None:
            raise NotFoundError(f"订单不存在: {order_no}")
        # 调用售后服务综合订单、物流与历史记录进行分析
        result = AfterSalesService(session).analyze(
            order.id,
            description=description or "",
            refund_reason=refund_reason,
        )
        return result.model_dump(mode="json")


__all__ = ["analyze_after_sales"]
