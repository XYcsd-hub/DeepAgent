"""API v1 路由聚合模块：汇总各业务模块的路由并统一注册到全局 api_router。

实现了两个核心功能：
1. 模块导入：集中导入 v1 下各业务路由模块（认证、用户、客户、订单、物流、退款、投诉、工单、对话、Agent、Harness 等）。
2. 路由注册：遍历模块列表，将各模块的 ``router`` 挂载到统一路由器，供 main.py 以 /api/v1 前缀引入。

路由分组：
1. 基础业务：auth、users、customers、orders、logistics、refunds、complaints、tickets
2. 智能能力：chat、agents、harness、tools、skills、memory、knowledge
3. 管理监控：permissions、sandbox、tasks、events、monitor、health

核心流程：
1. 模块导入（app.api.v1）
集中加载业务路由
一次性导入 v1 下各业务模块（auth、users、orders、chat、agents 等），获得各模块的 router 实例。

2. 路由注册（api_router）
统一挂载子路由
遍历模块列表调用 api_router.include_router(module.router)，按模块内 prefix 与 tags 完成挂载，供 main.py 以 /api/v1 前缀引入。

3. 路由导出（__all__）
暴露统一路由器
通过 __all__ 导出 api_router，作为 v1 版本所有 HTTP 接口的唯一注册入口。
"""

from fastapi import APIRouter

from app.api.v1 import (
    agents,
    auth,
    chat,
    complaints,
    customers,
    events,
    harness,
    health,
    knowledge,
    logistics,
    memory,
    monitor,
    orders,
    permissions,
    refunds,
    sandbox,
    skills,
    tasks,
    tickets,
    tools,
    users,
)

# 全局 v1 路由器：承载所有业务模块子路由
api_router = APIRouter()

# 按模块顺序注册子路由（模块内 router 自带 prefix 与 tags）
for module in (
    auth,
    users,
    customers,
    orders,
    logistics,
    refunds,
    complaints,
    tickets,
    chat,
    agents,
    harness,
    tools,
    skills,
    memory,
    knowledge,
    permissions,
    sandbox,
    tasks,
    events,
    monitor,
    health,
):
    api_router.include_router(module.router)

__all__ = ["api_router"]
