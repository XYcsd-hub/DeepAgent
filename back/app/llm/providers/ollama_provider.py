"""Ollama 本地模型 Provider 模块。

通过 httpx 调用 Ollama 的 ``/api/chat`` 接口：
1. 请求构造：把消息、温度、最大生成数组装为 Ollama 请求体（``options`` 字段）。
2. 同步/异步调用：分别使用 ``httpx.Client`` 与 ``httpx.AsyncClient`` 发起请求。
3. 响应解析：兼容 chat 接口的 ``message.content`` 与 generate 接口的 ``response``。

核心流程：
1. 地址构建（OllamaProvider.endpoint）
拼装对话接口地址
去除 base_url 末尾斜杠后拼接 ``/api/chat`` 作为请求地址。

2. 请求构造（OllamaProvider._payload）
组装 Ollama 请求体
写入 model、messages、stream 字段，并将 temperature 与 max_tokens（映射为 num_predict）放入 options，缺省时回退 config 值。

3. 同步调用（OllamaProvider.chat）
发起同步 HTTP 请求
使用 httpx.Client 以配置超时 POST 到 endpoint，检查 HTTP 状态后解析响应。

4. 异步调用（OllamaProvider.achat）
发起异步 HTTP 请求
使用 httpx.AsyncClient 异步 POST 到 endpoint，检查状态后解析响应。

5. 响应提取（OllamaProvider._extract）
读取文本内容
优先取 ``message.content``，为空时回退 ``response`` 字段并去除首尾空白。
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.llm.model_config import ModelConfig
from app.llm.providers.base import BaseLLMProvider

logger = logging.getLogger(__name__)


# Ollama 本地模型 Provider
class OllamaProvider(BaseLLMProvider):
    """调用 Ollama ``/api/chat``。"""

    name = "ollama"

    # ---- 初始化
    def __init__(self, config: ModelConfig) -> None:
        self.config = config

    # ---- 拼装对话接口地址
    @property
    def endpoint(self) -> str:
        return f"{self.config.base_url.rstrip('/')}/api/chat"

    # ---- 构造请求体（temperature / num_predict 对应 Ollama options）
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

    # ---- 同步对话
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

    # ---- 异步对话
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

    # ---- 从响应中提取文本内容
    @staticmethod
    def _extract(payload: dict[str, Any]) -> str:
        message = payload.get("message") or {}
        return (message.get("content") or payload.get("response") or "").strip()
