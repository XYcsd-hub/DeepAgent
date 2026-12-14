"""API v1 路由聚合。"""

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

api_router = APIRouter()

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
