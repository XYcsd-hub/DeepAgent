"""工具：物流状态分析与异常建议（只读，需权限 logistics:read）。

输入运单号或订单号，调用 LogisticsService 查询物流轨迹，
并返回是否异常（延误/停滞/丢件）及处理建议。

核心流程：
1. 参数与权限校验（@tool / analyze_logistics）
校验查询标识
装饰器声明 logistics:read 权限与低风险，参数支持 logistics_no 或 order_no。
函数取首个非空标识，均为空时抛出 BusinessError。

2. 数据库访问（session_scope）
获取事务会话
通过 session_scope 打开数据库事务上下文。
为物流服务提供查询会话。

3. 查询与异常分析（LogisticsService.track / LogisticsService.analyze）
执行物流状态分析
先按标识调用 track 查询轨迹取得 logistics_id。
再调用 analyze 判断是否延误、停滞或丢件并生成处理建议。

4. 返回标准结果（analyze_logistics）
输出 JSON 字典
调用 model_dump(mode="json") 将分析结果转为 JSON 兼容字典。
返回物流异常判断结果与处理建议。
"""

from __future__ import annotations

from app.core.exceptions import BusinessError
from app.database.postgres.connection import session_scope
from app.harness.tool_manager.tool_schema import tool
from app.services.logistics_service import LogisticsService


# 物流状态分析工具
@tool(
    name="analyze_logistics",
    description="分析物流状态是否异常（延误/停滞/丢件），并给出处理建议",
    parameters={
        "type": "object",
        "properties": {
            "logistics_no": {"type": "string", "description": "运单号，可留空改用订单号"},
            "order_no": {"type": "string", "description": "订单号，可留空改用运单号"},
        },
        "required": [],
        "additionalProperties": False,
    },
    permission="logistics:read",
    risk_level="low",
    tags=["logistics", "read", "analysis"],
)
def analyze_logistics(
    logistics_no: str | None = None, order_no: str | None = None
) -> dict:
    """按运单号或订单号分析物流状态。

    参数：
        logistics_no：运单号（可选，与 order_no 二选一）。
        order_no：订单号（可选）。
    返回物流异常分析结果（model_dump 为 JSON 兼容字典）。
    """
    # 取首个非空标识作为查询依据
    reference = (logistics_no or order_no or "").strip()
    if not reference:
        raise BusinessError("请提供 logistics_no 或 order_no")
    with session_scope() as session:
        service = LogisticsService(session)
        # 先查询轨迹拿到物流ID，再执行异常分析
        tracking = service.track(reference)
        return service.analyze(tracking.logistics_id).model_dump(mode="json")


__all__ = ["analyze_logistics"]
