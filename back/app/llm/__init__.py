"""LLM 接入层（大模型统一接入包）。

负责屏蔽不同大模型后端的差异，向上层提供统一的对话调用能力：
1. 模型配置：读取 OpenAI 兼容模型与 Ollama 的参数配置。
2. Provider 抽象：定义同步/异步对话接口，并提供 Mock / OpenAI / Ollama 三种实现。
3. 工厂与降级：按配置创建 Provider，配置缺失或调用失败时自动降级为 Mock。
4. 统一管理：提供同步/异步对话、JSON 解析与异常兜底能力。

对外主要导出 ``llm_manager`` 单例与模型配置工具。

核心流程：
1. 接口抽象（BaseLLMProvider）
定义统一模型接口
BaseLLMProvider 声明同步 chat 抽象方法与默认复用同步实现的异步 achat 方法，供各后端继承。

2. 后端实现（MockProvider / OpenAIProvider / OllamaProvider）
封装具体模型调用
MockProvider 提供离线确定性回复，OpenAIProvider 调用 OpenAI 兼容接口，OllamaProvider 调用本地 Ollama 服务。

3. 工厂创建（LLMFactory.create）
按配置选择后端
LLMFactory 读取 settings.llm_provider（openai / ollama / auto / mock），配置缺失或创建异常时降级为 MockProvider。

4. 统一管理（llm_manager）
对外提供对话入口
llm_manager 延迟初始化 Provider，提供 chat / achat 同步异步调用、chat_json 与 parse_json 容错解析能力。

5. 包级导出（__init__）
暴露公共接口
导出 llm_manager 单例以及 ModelConfig、get_model_config、get_ollama_config 供业务层使用。
"""

from app.llm.llm_manager import llm_manager
from app.llm.model_config import ModelConfig, get_model_config, get_ollama_config

__all__ = ["llm_manager", "ModelConfig", "get_model_config", "get_ollama_config"]
