"""LLM Provider 抽象基类。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseLLMProvider(ABC):
    """所有大模型 Provider 的统一接口。"""

    name: str = "base"

    @abstractmethod
    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """同步对话，返回纯文本。"""

    async def achat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """异步对话；默认回退到同步实现。"""
        return self.chat(messages, temperature=temperature, max_tokens=max_tokens)
