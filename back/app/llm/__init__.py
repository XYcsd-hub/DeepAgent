"""LLM 接入层。"""

from app.llm.llm_manager import llm_manager
from app.llm.model_config import ModelConfig, get_model_config, get_ollama_config

__all__ = ["llm_manager", "ModelConfig", "get_model_config", "get_ollama_config"]
