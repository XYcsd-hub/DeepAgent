"""RAG 文本切分：面向中文客服知识库的段落 / 句子感知切分。

策略：
1. 先按空行/标题切分为段落；
2. 段落超长时按中文句末标点（。！？；）切句；
3. 句子仍超长时按字符硬切；
4. 相邻块之间保留 overlap 个字符的重叠，避免语义割裂。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

_SENTENCE_END = re.compile(r"(?<=[。！？!?；;\n])")


class TextSplitter:
    """中文友好的递归字符切分器。"""

    def __init__(
        self,
        chunk_size: int | None = None,
        overlap: int | None = None,
    ) -> None:
        self.chunk_size = max(120, int(chunk_size or 500))
        self.overlap = max(0, min(int(overlap if overlap is not None else 80), self.chunk_size // 2))

    # ------------------------------------------------------------------ 切分
    def split_text(self, text: str) -> list[str]:
        """把长文本切分为若干块。"""
        normalized = self._normalize(text)
        if not normalized:
            return []
        paragraphs = [item.strip() for item in re.split(r"\n{2,}", normalized) if item.strip()]
        chunks: list[str] = []
        buffer = ""
        for paragraph in paragraphs:
            pieces = self._split_paragraph(paragraph)
            for piece in pieces:
                if not buffer:
                    buffer = piece
                elif len(buffer) + len(piece) + 1 <= self.chunk_size:
                    buffer = f"{buffer}\n{piece}"
                else:
                    chunks.append(buffer.strip())
                    buffer = self._with_overlap(buffer) + piece
                    if len(buffer) > self.chunk_size:
                        chunks.extend(self._hard_split(buffer))
                        buffer = ""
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

    def split_document(
        self, text: str, metadata: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """切分文档并返回带元数据的块列表。"""
        metadata = metadata or {}
        chunks: list[dict[str, Any]] = []
        for index, content in enumerate(self.split_text(text)):
            chunk_meta = dict(metadata)
            chunk_meta["chunk_index"] = index
            chunks.append({"chunk_index": index, "content": content, "metadata": chunk_meta})
        return chunks

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _normalize(text: str) -> str:
        text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    def _split_paragraph(self, paragraph: str) -> list[str]:
        if len(paragraph) <= self.chunk_size:
            return [paragraph]
        sentences = [item.strip() for item in _SENTENCE_END.split(paragraph) if item.strip()]
        pieces: list[str] = []
        buffer = ""
        for sentence in sentences:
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

    def _with_overlap(self, text: str) -> str:
        if self.overlap <= 0:
            return ""
        return text[-self.overlap :]

    def _hard_split(self, text: str) -> list[str]:
        step = max(1, self.chunk_size - self.overlap)
        return [
            text[start : start + self.chunk_size]
            for start in range(0, len(text), step)
            if text[start : start + self.chunk_size].strip()
        ]


def default_splitter() -> TextSplitter:
    """按全局配置创建默认切分器（块大小取 rag_max_doc_chars 的 1/3 左右）。"""
    size = max(300, min(int(getattr(settings, "rag_max_doc_chars", 1500)) // 3, 800))
    return TextSplitter(chunk_size=size, overlap=60)
