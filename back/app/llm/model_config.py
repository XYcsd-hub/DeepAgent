"""模型参数配置。"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings


@dataclass(frozen=True)
class ModelConfig:
    """OpenAI 兼容模型配置。"""

    provider: str
    name: str
    base_url: str
    api_key: str
    temperature: float
    max_tokens: int
    timeout: int


def get_model_config(provider: str | None = None) -> ModelConfig:
    """读取 OpenAI 兼容模型配置。"""
    return ModelConfig(
        provider=provider or settings.llm_provider,
        name=settings.llm_name,
        base_url=settings.llm_url,
        api_key=settings.llm_key,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
        timeout=settings.llm_timeout,
    )


def get_ollama_config() -> ModelConfig:
    """读取 Ollama 模型配置。"""
    return ModelConfig(
        provider="ollama",
        name=settings.ollama_model,
        base_url=settings.ollama_base_url,
        api_key="",
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
        timeout=settings.llm_timeout,
    )


MODEL_PROVIDERS = ("mock", "openai", "ollama", "auto")
