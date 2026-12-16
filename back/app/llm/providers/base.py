"""LLM Provider 抽象基类模块。

定义所有大模型后端必须遵守的统一接口：
1. ``chat``：同步对话方法（抽象方法，子类必须实现）。
2. ``achat``：异步对话方法，默认回退到同步实现，子类可覆写为原生异步。

核心流程：
1. 接口声明（BaseLLMProvider）
定义 Provider 基类
基于 ABC 声明 Provider 统一接口，并约定类属性 name 表示后端名称。

2. 同步对话（chat）
约束子类实现
以 @abstractmethod 声明 chat(messages, temperature, max_tokens) -> str，要求子类返回纯文本回复。

3. 异步对话（achat）
提供默认异步实现
默认直接调用同步 chat 方法并返回结果，子类可覆写为原生异步调用。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


# 大模型 Provider 抽象基类
class BaseLLMProvider(ABC):
    """所有大模型 Provider 的统一接口。"""

    name: str = "base"

    # ---- 同步对话（子类必须实现）
    @abstractmethod
    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """同步对话，返回纯文本。"""

    # ---- 异步对话（默认复用同步实现）
    async def achat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """异步对话；默认回退到同步实现。"""
        return self.chat(messages, temperature=temperature, max_tokens=max_tokens)
