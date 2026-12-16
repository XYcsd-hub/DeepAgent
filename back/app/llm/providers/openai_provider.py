"""OpenAI 兼容接口 Provider（DeepSeek / Qwen / vLLM / OpenAI 等）。

通过 httpx 调用 ``{base_url}/chat/completions`` 接口：
1. 地址与鉴权：自动补全接口路径，按配置生成 Bearer 鉴权头。
2. 请求构造：组装模型名、消息、温度、最大 token 数与 stream 开关。
3. 同步/异步调用：使用 httpx 发起 POST 请求并检查 HTTP 状态。
4. 响应解析：兼容多模态分段 content，并在 content 为空时回退 reasoning_content。

核心流程：
1. 地址与鉴权（OpenAIProvider.endpoint / _headers）
准备请求地址与请求头
endpoint 在 base_url 后补全 ``/chat/completions``（已含完整路径时直接使用）；_headers 设置 JSON 头并按 api_key 可选添加 Bearer 鉴权。

2. 请求构造（OpenAIProvider._payload）
组装请求体
写入 model、messages、temperature、max_tokens 与 stream 字段，temperature 与 max_tokens 缺省时使用 config 值。

3. 同步调用（OpenAIProvider.chat）
发起同步 HTTP 请求
使用 httpx.Client 以配置超时 POST 请求，检查 HTTP 状态后调用 _extract 解析文本。

4. 异步调用（OpenAIProvider.achat）
发起异步 HTTP 请求
使用 httpx.AsyncClient 异步 POST 请求，检查状态后调用 _extract 解析文本。

5. 响应解析（OpenAIProvider._extract）
提取回复文本
取 choices[0].message.content，兼容多模态分段列表拼接，content 为空时回退 reasoning_content 并去除首尾空白。
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.llm.model_config import ModelConfig
from app.llm.providers.base import BaseLLMProvider

logger = logging.getLogger(__name__)


# OpenAI 兼容接口 Provider
class OpenAIProvider(BaseLLMProvider):
    """调用 ``{base_url}/chat/completions``。"""

    name = "openai"

    # ---- 初始化
    def __init__(self, config: ModelConfig) -> None:
        self.config = config

    # ---- 拼装对话接口地址（兼容 base_url 已包含完整路径的情况）
    @property
    def endpoint(self) -> str:
        base = self.config.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    # ---- 构造请求头（含可选 Bearer 鉴权）
    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    # ---- 构造请求体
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
                headers=self._headers(),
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
                headers=self._headers(),
                json=self._payload(messages, temperature, max_tokens),
            )
            response.raise_for_status()
            return self._extract(response.json())

    # ---- 从响应中提取文本内容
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
