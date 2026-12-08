"""LLM 工厂：按配置创建 Provider，失败自动降级 Mock。"""

from __future__ import annotations

import logging

from app.core.config import settings
from app.llm.model_config import get_model_config, get_ollama_config
from app.llm.providers.base import BaseLLMProvider
from app.llm.providers.mock_provider import MockProvider
from app.llm.providers.ollama_provider import OllamaProvider
from app.llm.providers.openai_provider import OpenAIProvider

logger = logging.getLogger(__name__)


class LLMFactory:
    """根据 ``settings.llm_provider`` 选择模型后端。"""

    @staticmethod
    def create(provider: str | None = None) -> BaseLLMProvider:
        name = (provider or settings.llm_provider or "mock").strip().lower()
        try:
            if name == "openai":
                config = get_model_config("openai")
                if not config.api_key:
                    logger.warning("LLM_PROVIDER=openai 但未配置 LLM_KEY，降级 mock")
                    return MockProvider()
                return OpenAIProvider(config)
            if name == "ollama":
                return OllamaProvider(get_ollama_config())
            if name == "auto":
                config = get_model_config("auto")
                if config.api_key and config.base_url:
                    return OpenAIProvider(config)
                logger.info("LLM_PROVIDER=auto 未检测到远程模型配置，使用 mock")
                return MockProvider()
        except Exception as exc:  # pragma: no cover - 配置异常兜底
            logger.warning("创建 LLM Provider 失败，降级 mock: %s", exc)
        return MockProvider()
