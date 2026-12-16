"""投诉类工具包。

集中存放客户投诉受理与跟踪相关工具：
1. 分析投诉内容（类别、情感、严重程度与根因，只读）。
2. 生成投诉处理方案与回复话术（只读）。
3. 创建投诉记录（写操作，需 complaint:create 权限）。
4. 查询投诉进度与跟踪信息（只读，需 complaint:read 权限）。

核心流程：
1. 导入投诉工具（create_complaint / get_complaint_tracking）
聚合子模块入口
从 create_complaint、get_complaint_tracking 模块导入同名工具函数。
导入时触发 @tool 装饰器完成工具注册。

2. 导出对外工具（__all__）
明确包接口
通过 __all__ 仅暴露 create_complaint 与 get_complaint_tracking 两个写/查工具。
供上层工具注册入口按需引用。
"""

from app.tools.complaint.create_complaint import create_complaint
from app.tools.complaint.get_complaint_tracking import get_complaint_tracking

__all__ = ["create_complaint", "get_complaint_tracking"]
