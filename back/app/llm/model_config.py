"""模型参数配置模块。

负责把全局配置 ``app.core.config.settings`` 中的 LLM 相关参数整理成不可变的
``ModelConfig`` 对象，供各 Provider 使用：
1. ``get_model_config``：读取 OpenAI 兼容模型（DeepSeek / Qwen / vLLM 等）配置。
2. ``get_ollama_config``：读取本地 Ollama 模型配置。
3. ``MODEL_PROVIDERS``：声明支持的 Provider 名称列表。

核心流程：
1. 配置结构（ModelConfig）
定义不可变配置
冻结数据类 ModelConfig 保存 provider、name、base_url、api_key、temperature、max_tokens 与 timeout 字段。

2. OpenAI 配置读取（get_model_config）
整理远程模型参数
从 settings 读取 llm_name、llm_url、llm_key 等字段组装 ModelConfig，provider 未指定时取自 settings.llm_provider。

3. Ollama 配置读取（get_ollama_config）
整理本地模型参数
从 settings 读取 ollama_model 与 ollama_base_url，api_key 置空并复用 llm_temperature、llm_max_tokens 与 llm_timeout。

4. 后端清单（MODEL_PROVIDERS）
声明支持的后端名称
以元组形式列出 mock、openai、ollama、auto 四种可选 Provider。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings


# 模型配置数据类（不可变，创建后不可修改）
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


# 读取 OpenAI 兼容模型配置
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


# 读取 Ollama 本地模型配置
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


# 支持的模型后端名称
MODEL_PROVIDERS = ("mock", "openai", "ollama", "auto")
