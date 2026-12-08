"""Ollama 本地模型 Provider。"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.llm.model_config import ModelConfig
from app.llm.providers.base import BaseLLMProvider

logger = logging.getLogger(__name__)


class OllamaProvider(BaseLLMProvider):
    """调用 Ollama ``/api/chat``。"""

    name = "ollama"

    def __init__(self, config: ModelConfig) -> None:
        self.config = config

    @property
    def endpoint(self) -> str:
        return f"{self.config.base_url.rstrip('/')}/api/chat"

    def _payload(
        self,
        messages: list[dict[str, Any]],
        temperature: float | None,
        max_tokens: int | None,
        stream: bool = False,
    ) -> dict[str, Any]:
        return {
            "model": self.config.name,
            "messages": messages,
            "stream": stream,
            "options": {
                "temperature": self.config.temperature
                if temperature is None
                else temperature,
                "num_predict": self.config.max_tokens
                if max_tokens is None
                else max_tokens,
            },
        }

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        with httpx.Client(timeout=self.config.timeout) as client:
            response = client.post(
                self.endpoint,
                json=self._payload(messages, temperature, max_tokens),
            )
            response.raise_for_status()
            return self._extract(response.json())

    async def achat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        async with httpx.AsyncClient(timeout=self.config.timeout) as client:
            response = await client.post(
                self.endpoint,
                json=self._payload(messages, temperature, max_tokens),
            )
            response.raise_for_status()
            return self._extract(response.json())

    @staticmethod
    def _extract(payload: dict[str, Any]) -> str:
        message = payload.get("message") or {}
        return (message.get("content") or payload.get("response") or "").strip()
