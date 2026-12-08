"""LLM 统一管理：Provider 选择、同步/异步调用、JSON 解析与降级。"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.llm.llm_factory import LLMFactory
from app.llm.model_config import ModelConfig, get_model_config
from app.llm.providers.base import BaseLLMProvider
from app.llm.providers.mock_provider import MockProvider, build_mock_reply

logger = logging.getLogger(__name__)

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class LLMManager:
    """对上层屏蔽具体模型实现；任何失败都降级为 Mock，不阻断 Agent。"""

    def __init__(self) -> None:
        self._provider: BaseLLMProvider | None = None
        self._last_error: str | None = None

    # ------------------------------------------------------------------ 基础
    def _get_provider(self) -> BaseLLMProvider:
        if self._provider is None:
            self._provider = LLMFactory.create()
            logger.info("LLM Provider 初始化: %s", self._provider.name)
        return self._provider

    @property
    def provider(self) -> str:
        return self._get_provider().name

    @property
    def config(self) -> ModelConfig:
        return get_model_config()

    def is_available(self) -> bool:
        """mock 模式也视为可用；远程不可用时调用会自动降级。"""
        return True

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def reset(self) -> None:
        """重置 Provider（配置热更新或测试使用）。"""
        self._provider = None

    # ------------------------------------------------------------------ 调用
    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        normalized = self._normalize(messages)
        try:
            content = self._get_provider().chat(
                normalized, temperature=temperature, max_tokens=max_tokens
            )
            if content and content.strip():
                return content.strip()
        except Exception as exc:  # pragma: no cover - 远程依赖
            self._last_error = str(exc)
            logger.warning("LLM 同步调用失败，降级 mock: %s", exc)
        return build_mock_reply(normalized)

    async def achat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        normalized = self._normalize(messages)
        try:
            content = await self._get_provider().achat(
                normalized, temperature=temperature, max_tokens=max_tokens
            )
            if content and content.strip():
                return content.strip()
        except Exception as exc:  # pragma: no cover - 远程依赖
            self._last_error = str(exc)
            logger.warning("LLM 异步调用失败，降级 mock: %s", exc)
        provider = MockProvider(delay_ms=0)
        return await provider.achat(normalized)

    def chat_json(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        """要求模型返回 JSON，解析失败返回空 dict（调用方需容错）。"""
        text = self.chat(
            messages, temperature=temperature or 0.1, max_tokens=max_tokens
        )
        return self.parse_json(text)

    @staticmethod
    def parse_json(text: str) -> dict[str, Any]:
        if not text:
            return {}
        candidates: list[str] = []
        match = _JSON_BLOCK_RE.search(text)
        if match:
            candidates.append(match.group(1))
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            candidates.append(text[start : end + 1])
        for candidate in candidates:
            try:
                payload = json.loads(candidate)
                if isinstance(payload, dict):
                    return payload
            except json.JSONDecodeError:
                continue
        return {}

    @staticmethod
    def _normalize(messages: list[dict[str, Any]] | str) -> list[dict[str, Any]]:
        if isinstance(messages, str):
            return [{"role": "user", "content": messages}]
        normalized: list[dict[str, Any]] = []
        for message in messages:
            if not isinstance(message, dict):
                normalized.append({"role": "user", "content": str(message)})
                continue
            role = str(message.get("role") or "user")
            content = message.get("content")
            if content is None:
                content = message.get("text") or ""
            normalized.append({"role": role, "content": str(content)})
        return normalized


llm_manager = LLMManager()
