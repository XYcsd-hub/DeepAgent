"""RAG 上下文构建：把检索结果拼装成带引用的上下文字符串。

供 Agent 提示词与知识问答接口复用，控制总字符数并保留来源信息：
1. 逐条拼接：按检索顺序把文本块拼成带编号、标题、来源与相关度的段落。
2. 长度控制：超过最大字符数时停止追加并对超长上下文做截断提示。
3. 来源追踪：同步生成 sources 列表，便于前端展示引用出处。

核心流程：
1. 配置初始化（ContextBuilder.__init__）
读取长度与块数上限
从参数或 settings 读取 rag_max_context_chars（默认 6000）与 rag_candidate_k（默认 10）作为 max_chars 与 max_chunks。

2. 逐条拼接（ContextBuilder.build）
生成带引用的知识段落
遍历前 max_chunks 条结果，跳过空正文，按编号、标题、来源与相关度拼装每个文本块。

3. 长度控制（ContextBuilder.build）
限制上下文大小
累加字符数超过 max_chars 时提前停止追加（至少保留第一块），最终上下文仍超长则截断并追加截断提示。

4. 来源追踪（ContextBuilder.build）
输出引用信息
同步收集每个已用文本块的 index、title、source、score 与 doc_id 到 sources 列表，返回 query、context、sources、used 结构。

5. 提示词格式化（ContextBuilder.format_prompt）
生成可直接使用的段落
调用 build 获取上下文，为空时返回未检索到知识的提示，否则拼接为知识库检索结果前缀段落；模块底部提供全局单例 context_builder。
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)


# 上下文拼装器
class ContextBuilder:
    """检索上下文拼装器。"""

    # ---- 初始化（读取最大字符数与最大块数配置）
    def __init__(
        self,
        max_chars: int | None = None,
        max_chunks: int | None = None,
    ) -> None:
        self.max_chars = int(max_chars or getattr(settings, "rag_max_context_chars", 6000) or 6000)
        self.max_chunks = int(max_chunks or getattr(settings, "rag_candidate_k", 10) or 10)

    # ---- 构建带引用的上下文文本与来源列表
    def build(
        self, query: str, results: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """构建上下文字符串，返回 ``{"context", "sources", "used"}``。"""
        results = results or []
        lines: list[str] = []
        sources: list[dict[str, Any]] = []
        used = 0
        for index, item in enumerate(results[: self.max_chunks], start=1):
            content = (item.get("content") or "").strip()
            if not content:
                continue
            metadata = item.get("metadata") or {}
            title = metadata.get("title") or item.get("source") or f"知识片段{index}"
            source = item.get("source") or metadata.get("source") or "knowledge"
            block = f"[{index}] 《{title}》来源：{source}（相关度 {item.get('score', 0)}）\n{content}"
            # 若追加当前块会超出最大字符数，则提前结束拼装（至少保留第一块）
            if lines and sum(len(line) for line in lines) + len(block) > self.max_chars:
                break
            lines.append(block)
            sources.append(
                {
                    "index": index,
                    "title": title,
                    "source": source,
                    "score": item.get("score", 0.0),
                    "doc_id": item.get("doc_id") or metadata.get("doc_id"),
                }
            )
            used += 1
        context = "\n\n".join(lines)
        if len(context) > self.max_chars:
            context = context[: self.max_chars] + "\n...(上下文已截断)"
        return {
            "query": query,
            "context": context,
            "sources": sources,
            "used": used,
        }

    # ---- 生成可直接拼入提示词的知识段落
    def format_prompt(self, query: str, results: list[dict[str, Any]] | None = None) -> str:
        """生成可直接拼进提示词的中文知识段落。"""
        built = self.build(query, results)
        if not built["context"]:
            return "（未检索到相关知识，请基于平台通用规则谨慎回答，并建议转人工核实。）"
        return f"以下是知识库检索结果，请优先据此回答：\n\n{built['context']}"


# 全局单例
context_builder = ContextBuilder()
