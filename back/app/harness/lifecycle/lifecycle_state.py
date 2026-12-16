"""生命周期状态定义与合法流转。

职责说明：
统一定义 Agent / 运行实例的生命周期状态取值，并约束各状态之间允许的流转方向，
避免出现非法状态跳转。

核心功能：
1. 状态枚举 LifecycleState：定义从创建到销毁的 9 个标准生命周期状态。
2. 流转表 TRANSITIONS：声明每个状态允许迁移到的目标状态集合。
3. 流转校验 can_transition：判断当前状态到目标状态的迁移是否合法（同状态幂等允许）。

核心流程：
1. 状态枚举（LifecycleState）
定义生命周期状态
声明 created、initializing、ready、running、paused、stopping、stopped、failed、destroyed 共 9 个字符串枚举状态。

2. 流转规则（TRANSITIONS）
声明合法迁移目标
用字典映射每个状态允许迁移到的目标状态集合，其中 destroyed 为空集合表示终态。

3. 状态规范化（normalize_state）
统一状态类型
把字符串或枚举输入转为小写后构造 LifecycleState 枚举，非法取值会抛出 ValueError。

4. 流转校验（can_transition）
判断迁移是否合法
规范化当前状态与目标状态，相同状态视为幂等直接返回 True，否则检查目标状态是否在当前状态的 TRANSITIONS 集合中。
"""

from __future__ import annotations

from enum import Enum


# 生命周期状态枚举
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

# 终态集合：已停止、失败与已销毁（注：仍允许按流转表恢复或销毁）
TERMINAL_STATES = {LifecycleState.STOPPED, LifecycleState.FAILED, LifecycleState.DESTROYED}


# 把字符串或枚举统一转换为 LifecycleState 枚举
def normalize_state(value: str | LifecycleState) -> LifecycleState:
    """把字符串/枚举统一为 LifecycleState。"""
    if isinstance(value, LifecycleState):
        return value
    return LifecycleState(str(value).lower())


# 判断状态流转是否合法（同状态视为幂等，允许）
def can_transition(current: str | LifecycleState, target: str | LifecycleState) -> bool:
    """判断状态流转是否合法（同状态视为幂等，允许）。"""
    source = normalize_state(current)
    destination = normalize_state(target)
    if source == destination:
        return True
    return destination in TRANSITIONS.get(source, set())
