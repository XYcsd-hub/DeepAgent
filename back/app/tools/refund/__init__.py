"""退款类工具包。

集中存放退款与售后相关工具：
1. 检查订单退款资格（只读）。
2. 创建退款申请（写操作，需 refund:create 权限）。
3. 查询退款状态与进度（只读）。
4. 分析售后问题并给出处理建议（只读）。

核心流程：
1. 工具导入（analyze_after_sales）
加载退款工具实现
从 app.tools.refund.analyze_after_sales 导入售后问题分析工具函数 analyze_after_sales。

2. 包接口导出（__all__）
声明公开工具
通过 __all__ 仅对外导出 analyze_after_sales，作为退款类工具的统一包入口。

3. 工具注册（@tool）
接入工具管理框架
子模块中的工具函数通过 @tool 装饰器声明名称、参数、权限与风险等级，由 ToolManager 统一调度。
"""

from app.tools.refund.analyze_after_sales import analyze_after_sales

__all__ = ["analyze_after_sales"]
