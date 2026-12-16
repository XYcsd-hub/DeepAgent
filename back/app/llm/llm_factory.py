"""LLM 工厂模块：按配置创建 Provider，失败自动降级 Mock。

实现了三个核心功能：
1. 后端选择：根据 ``settings.llm_provider`` 选择 openai / ollama / auto / mock。
2. 配置校验：OpenAI 模式缺少 API Key 时记录告警并降级为 Mock。
3. 异常兜底：Provider 创建过程出现任何异常都回退到 Mock，避免阻断 Agent。

核心流程：
1. 后端选择（LLMFactory.create）
解析目标后端名称
读取入参或 settings.llm_provider（默认 mock），转为小写后进入对应分支。

2. OpenAI 兼容后端（get_model_config / OpenAIProvider）
创建远程模型实例
openai 模式读取 get_model_config("openai")，未配置 api_key 时记录告警并返回 MockProvider，否则构造 OpenAIProvider。

3. 本地与自动模式（get_ollama_config / OllamaProvider）
构建本地或自动探测后端
ollama 模式读取 get_ollama_config() 创建 OllamaProvider；auto 模式在 api_key 与 base_url 均存在时使用 OpenAIProvider，否则回退 MockProvider。

4. 异常兜底（MockProvider）
保证调用不中断
创建过程抛出任何异常时记录 warning 告警，统一返回 MockProvider。
"""

from __future__ import annotations

import logging

from app.core.config import settings
from app.llm.model_config import get_model_config, get_ollama_config
from app.llm.providers.base import BaseLLMProvider
from app.llm.providers.mock_provider import MockProvider
from app.llm.providers.ollama_provider import OllamaProvider
from app.llm.providers.openai_provider import OpenAIProvider

logger = logging.getLogger(__name__)


# LLM Provider 工厂
class LLMFactory:
    """根据 ``settings.llm_provider`` 选择模型后端。"""

    # ---- 创建 Provider 实例
    @staticmethod
    def create(provider: str | None = None) -> BaseLLMProvider:
        # 未显式指定时读取全局配置，默认使用 mock
        name = (provider or settings.llm_provider or "mock").strip().lower()
        try:
            # OpenAI 兼容接口（DeepSeek / Qwen / vLLM / OpenAI 等）
            if name == "openai":
                config = get_model_config("openai")
                if not config.api_key:
                    logger.warning("LLM_PROVIDER=openai 但未配置 LLM_KEY，降级 mock")
                    return MockProvider()
                return OpenAIProvider(config)
            # 本地 Ollama 服务
            if name == "ollama":
                return OllamaProvider(get_ollama_config())
            # 自动探测：优先使用已配置的远程模型，否则回退 mock
            if name == "auto":
                config = get_model_config("auto")
                if config.api_key and config.base_url:
                    return OpenAIProvider(config)
                logger.info("LLM_PROVIDER=auto 未检测到远程模型配置，使用 mock")
                return MockProvider()
        except Exception as exc:  # pragma: no cover - 配置异常兜底
            logger.warning("创建 LLM Provider 失败，降级 mock: %s", exc)
        # 未匹配到有效 Provider 或发生异常时统一返回 Mock
        return MockProvider()
