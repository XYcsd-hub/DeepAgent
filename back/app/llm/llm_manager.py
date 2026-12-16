"""LLM 统一管理模块：Provider 选择、同步/异步调用、JSON 解析与降级。

实现了五个核心功能：
1. 延迟初始化：首次调用时通过工厂创建并缓存 Provider，支持 reset 重置。
2. 同步调用：``chat`` 调用模型，失败或返回空内容时自动降级 Mock。
3. 异步调用：``achat`` 异步调用模型，失败时降级异步 Mock。
4. JSON 提取：``chat_json`` / ``parse_json`` 从模型文本中容错解析 JSON 对象。
5. 消息规范化：``_normalize`` 将字符串或异构消息统一为 ``role/content`` 结构。

核心流程：
1. 延迟初始化（_get_provider / reset）
获取并缓存 Provider
首次调用时通过 LLMFactory.create() 创建 Provider 并缓存，reset() 可清空缓存以便配置热更新或测试。

2. 消息规范化（_normalize）
统一消息结构
将字符串转为单条 user 消息，将异构消息统一为 role/content 结构，并兼容 text 字段。

3. 同步调用（chat）
执行同步对话
规范化消息后调用 Provider.chat，异常或返回空白时记录 last_error 并降级为 build_mock_reply 生成的 Mock 回复。

4. 异步调用（achat）
执行异步对话
调用 Provider.achat，异常或返回空白时使用 MockProvider(delay_ms=0) 的异步回复兜底。

5. JSON 解析（chat_json / parse_json）
提取结构化数据
chat_json 以默认 0.1 温度调用 chat，parse_json 优先解析 Markdown 代码块中的 JSON，再尝试首尾大括号截取，失败返回空 dict。
"""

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

# 匹配 Markdown 代码块中的 JSON 内容（```json {...} ``` 或 ``` {...} ```）
_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


# LLM 统一管理器
class LLMManager:
    """对上层屏蔽具体模型实现；任何失败都降级为 Mock，不阻断 Agent。"""

    # ---- 初始化
    def __init__(self) -> None:
        self._provider: BaseLLMProvider | None = None
        self._last_error: str | None = None

    # ------------------------------------------------------------------ 基础
    # 获取（并按需初始化）当前 Provider 单例
    def _get_provider(self) -> BaseLLMProvider:
        if self._provider is None:
            self._provider = LLMFactory.create()
            logger.info("LLM Provider 初始化: %s", self._provider.name)
        return self._provider

    # 当前 Provider 名称
    @property
    def provider(self) -> str:
        return self._get_provider().name

    # 当前模型配置
    @property
    def config(self) -> ModelConfig:
        return get_model_config()

    # 服务是否可用
    def is_available(self) -> bool:
        """mock 模式也视为可用；远程不可用时调用会自动降级。"""
        return True

    # 最近一次调用失败的错误信息
    @property
    def last_error(self) -> str | None:
        return self._last_error

    # 重置 Provider，便于配置热更新或测试
    def reset(self) -> None:
        """重置 Provider（配置热更新或测试使用）。"""
        self._provider = None

    # ------------------------------------------------------------------ 调用
    # 同步对话：远程调用异常或返回空时使用 Mock 兜底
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

    # 异步对话：远程调用异常或返回空时使用异步 Mock 兜底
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
        # 降级时使用无延迟 Mock，避免额外等待
        provider = MockProvider(delay_ms=0)
        return await provider.achat(normalized)

    # JSON 模式对话：以较低温度请求并解析为 dict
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

    # 从模型返回文本中容错提取 JSON 对象
    @staticmethod
    def parse_json(text: str) -> dict[str, Any]:
        if not text:
            return {}
        candidates: list[str] = []
        # 优先提取 ```json``` 代码块中的内容
        match = _JSON_BLOCK_RE.search(text)
        if match:
            candidates.append(match.group(1))
        # 退化方案：截取首个 '{' 到最后一个 '}' 之间的内容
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

    # 将不同形态的消息统一规范为标准 role/content 列表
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
            # 兼容使用 text 字段承载消息内容的调用方
            if content is None:
                content = message.get("text") or ""
            normalized.append({"role": role, "content": str(content)})
        return normalized


# 全局单例，供业务层直接复用
llm_manager = LLMManager()
