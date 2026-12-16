"""LLM Provider 子包。

封装各类大模型后端的统一实现，均继承自 ``BaseLLMProvider``：
- ``MockProvider``：离线演示与测试用的确定性回复，无需外部依赖。
- ``OpenAIProvider``：OpenAI 兼容接口（DeepSeek / Qwen / vLLM 等）。
- ``OllamaProvider``：本地 Ollama 服务。

集中导出基类与三种实现，便于工厂按配置选择。

核心流程：
1. 基类导入（BaseLLMProvider）
引入统一接口
从 base 模块导入 BaseLLMProvider 作为所有 Provider 的抽象基类。

2. 实现类导入（MockProvider / OpenAIProvider / OllamaProvider）
引入具体后端实现
分别导入离线 Mock、OpenAI 兼容接口与 Ollama 本地服务三种 Provider 实现。

3. 统一导出（__all__）
暴露子包公共接口
通过 __all__ 声明 BaseLLMProvider、MockProvider、OpenAIProvider、OllamaProvider 四个导出名称，供工厂按配置选择。
"""

from app.llm.providers.base import BaseLLMProvider
from app.llm.providers.mock_provider import MockProvider
from app.llm.providers.ollama_provider import OllamaProvider
from app.llm.providers.openai_provider import OpenAIProvider

__all__ = [
    "BaseLLMProvider",
    "MockProvider",
    "OpenAIProvider",
    "OllamaProvider",
]
