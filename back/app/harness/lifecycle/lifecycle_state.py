"""生命周期状态定义与合法流转。"""

from __future__ import annotations

from enum import Enum


class LifecycleState(str, Enum):
    CREATED = "created"
    INITIALIZING = "initializing"
    READY = "ready"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"
    DESTROYED = "destroyed"


# 允许的状态流转；失败可从任意运行态进入
TRANSITIONS: dict[LifecycleState, set[LifecycleState]] = {
    LifecycleState.CREATED: {LifecycleState.INITIALIZING, LifecycleState.DESTROYED},
    LifecycleState.INITIALIZING: {
        LifecycleState.READY,
        LifecycleState.FAILED,
        LifecycleState.DESTROYED,
    },
    LifecycleState.READY: {
        LifecycleState.RUNNING,
        LifecycleState.STOPPED,
        LifecycleState.DESTROYED,
    },
    LifecycleState.RUNNING: {
        LifecycleState.PAUSED,
        LifecycleState.STOPPING,
        LifecycleState.FAILED,
    },
    LifecycleState.PAUSED: {LifecycleState.RUNNING, LifecycleState.STOPPING},
    LifecycleState.STOPPING: {LifecycleState.STOPPED, LifecycleState.FAILED},
    LifecycleState.STOPPED: {LifecycleState.RUNNING, LifecycleState.DESTROYED},
    LifecycleState.FAILED: {LifecycleState.INITIALIZING, LifecycleState.DESTROYED},
    LifecycleState.DESTROYED: set(),
}

TERMINAL_STATES = {LifecycleState.STOPPED, LifecycleState.FAILED, LifecycleState.DESTROYED}


def normalize_state(value: str | LifecycleState) -> LifecycleState:
    """把字符串/枚举统一为 LifecycleState。"""
    if isinstance(value, LifecycleState):
        return value
    return LifecycleState(str(value).lower())


def can_transition(current: str | LifecycleState, target: str | LifecycleState) -> bool:
    """判断状态流转是否合法（同状态视为幂等，允许）。"""
    source = normalize_state(current)
    destination = normalize_state(target)
    if source == destination:
        return True
    return destination in TRANSITIONS.get(source, set())
