"""RAG 文本切分：面向中文客服知识库的段落 / 句子感知切分。

策略：
1. 先按空行/标题切分为段落；
2. 段落超长时按中文句末标点（。！？；）切句；
3. 句子仍超长时按字符硬切；
4. 相邻块之间保留 overlap 个字符的重叠，避免语义割裂。

核心功能：
1. TextSplitter.split_text：按段落、句子、硬切多层策略把长文本切成有重叠的块。
2. TextSplitter.split_document：在切块基础上为每块附加序号与元数据。
3. _normalize / _split_paragraph / _hard_split：归一化文本与内部切分辅助逻辑。
4. default_splitter：根据全局配置创建默认切分器。

核心流程：
1. 切分配置（TextSplitter.__init__）
确定块大小与重叠长度
chunk_size 下限为 120（默认 500），overlap 限制在 0 到块大小一半之间（默认 80）。

2. 文本归一化与分段（_normalize / split_text）
整理并切分段落
统一换行符、压缩空白与多余空行后，按连续空行切分为段落并逐段处理。

3. 句子切分（_split_paragraph）
处理超长段落
段落不超过块大小时直接返回，否则按中英文句末标点切句并合并到不超过块大小的片段，超长单句调用 _hard_split。

4. 块合并与重叠（split_text / _with_overlap / _hard_split）
组装重叠文本块
逐片段拼入缓冲，超出上限时输出当前块并用尾部 overlap 字符作为下一块前缀，仍超长则按固定步长硬切，最终去重去空返回。

5. 文档块组装（split_document）
附加序号与元数据
对 split_text 的每块复制元数据并写入 chunk_index，返回含 chunk_index、content、metadata 的块列表。

6. 默认切分器（default_splitter）
读取全局配置创建实例
取 rag_max_doc_chars 的约 1/3 并限制在 300~800 之间作为 chunk_size，overlap 固定 60 返回 TextSplitter。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

# 按中文/英文句末标点与换行切句的正则
_SENTENCE_END = re.compile(r"(?<=[。！？!?；;\n])")


# 中文友好的递归字符切分器
class TextSplitter:
    """中文友好的递归字符切分器。"""

    # 初始化块大小与相邻块重叠字符数
    def __init__(
        self,
        chunk_size: int | None = None,
        overlap: int | None = None,
    ) -> None:
        self.chunk_size = max(120, int(chunk_size or 500))
        # 重叠长度限制为块大小的一半，避免块之间过度重复
        self.overlap = max(0, min(int(overlap if overlap is not None else 80), self.chunk_size // 2))

    # ------------------------------------------------------------------ 切分
    # 把长文本切分为若干块
    def split_text(self, text: str) -> list[str]:
        """把长文本切分为若干块。"""
        normalized = self._normalize(text)
        if not normalized:
            return []
        # 先按连续空行切分为段落
        paragraphs = [item.strip() for item in re.split(r"\n{2,}", normalized) if item.strip()]
        chunks: list[str] = []
        buffer = ""
        for paragraph in paragraphs:
            # 每个段落内部先按句子切分
            pieces = self._split_paragraph(paragraph)
            for piece in pieces:
                if not buffer:
                    buffer = piece
                elif len(buffer) + len(piece) + 1 <= self.chunk_size:
                    # 未超过上限则拼接到当前缓冲块
                    buffer = f"{buffer}\n{piece}"
                else:
                    # 超过上限则输出当前块，并携带重叠部分开始新块
                    chunks.append(buffer.strip())
                    buffer = self._with_overlap(buffer) + piece
                    if len(buffer) > self.chunk_size:
                        chunks.extend(self._hard_split(buffer))
                        buffer = ""
        # 收尾：输出最后剩余的缓冲内容
        if buffer.strip():
            chunks.append(buffer.strip())
        # 去重且保证每块不超过上限
        result: list[str] = []
        for chunk in chunks:
            if len(chunk) <= self.chunk_size or len(chunk) <= self.chunk_size + self.overlap:
                result.append(chunk)
            else:
                result.extend(self._hard_split(chunk))
        return [item for item in result if item.strip()]

    # 切分文档并返回带元数据的块列表
    def split_document(
        self, text: str, metadata: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """切分文档并返回带元数据的块列表。"""
        metadata = metadata or {}
        chunks: list[dict[str, Any]] = []
        # 为每个文本块复制元数据并带上块序号
        for index, content in enumerate(self.split_text(text)):
            chunk_meta = dict(metadata)
            chunk_meta["chunk_index"] = index
            chunks.append({"chunk_index": index, "content": content, "metadata": chunk_meta})
        return chunks

    # ------------------------------------------------------------------ 内部
    # 统一换行符并压缩多余空白
    @staticmethod
    def _normalize(text: str) -> str:
        text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    # 把超长段落按句末标点切成不超过块大小的片段
    def _split_paragraph(self, paragraph: str) -> list[str]:
        if len(paragraph) <= self.chunk_size:
            return [paragraph]
        sentences = [item.strip() for item in _SENTENCE_END.split(paragraph) if item.strip()]
        pieces: list[str] = []
        buffer = ""
        for sentence in sentences:
            # 单句仍超长时先输出缓冲，再对该句做硬切
            if len(sentence) > self.chunk_size:
                if buffer:
                    pieces.append(buffer)
                    buffer = ""
                pieces.extend(self._hard_split(sentence))
                continue
            if not buffer:
                buffer = sentence
            elif len(buffer) + len(sentence) <= self.chunk_size:
                buffer += sentence
            else:
                pieces.append(buffer)
                buffer = sentence
        if buffer:
            pieces.append(buffer)
        return pieces or [paragraph[: self.chunk_size]]

    # 取文本尾部作为下一个块的重叠前缀
    def _with_overlap(self, text: str) -> str:
        if self.overlap <= 0:
            return ""
        return text[-self.overlap :]

    # 按固定步长对文本做字符级硬切
    def _hard_split(self, text: str) -> list[str]:
        step = max(1, self.chunk_size - self.overlap)
        return [
            text[start : start + self.chunk_size]
            for start in range(0, len(text), step)
            if text[start : start + self.chunk_size].strip()
        ]


# 按全局配置创建默认切分器
def default_splitter() -> TextSplitter:
    """按全局配置创建默认切分器（块大小取 rag_max_doc_chars 的 1/3 左右）。"""
    size = max(300, min(int(getattr(settings, "rag_max_doc_chars", 1500)) // 3, 800))
    return TextSplitter(chunk_size=size, overlap=60)
