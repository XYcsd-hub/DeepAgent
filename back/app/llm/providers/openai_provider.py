"""OpenAI 兼容接口 Provider（DeepSeek / Qwen / vLLM / OpenAI 等）。"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.llm.model_config import ModelConfig
from app.llm.providers.base import BaseLLMProvider

logger = logging.getLogger(__name__)


class OpenAIProvider(BaseLLMProvider):
    """调用 ``{base_url}/chat/completions``。"""

    name = "openai"

    def __init__(self, config: ModelConfig) -> None:
        self.config = config

    @property
    def endpoint(self) -> str:
        base = self.config.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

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
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": self.config.max_tokens if max_tokens is None else max_tokens,
            "stream": stream,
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
                headers=self._headers(),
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
                headers=self._headers(),
                json=self._payload(messages, temperature, max_tokens),
            )
            response.raise_for_status()
            return self._extract(response.json())

    @staticmethod
    def _extract(payload: dict[str, Any]) -> str:
        choices = payload.get("choices") or []
        if not choices:
            return ""
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, list):  # 兼容多模态分段
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        return (content or message.get("reasoning_content") or "").strip()
