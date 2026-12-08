"""RAG BM25 检索：纯 Python 实现的 Okapi BM25。

中文按“单字 + 2-gram”切分，英文按词切分；索引全量常驻内存，
适合客服知识库这类中小规模语料（万级块以内）。
"""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from typing import Any

logger = logging.getLogger(__name__)

_TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]+")
_CJK_PATTERN = re.compile(r"^[\u4e00-\u9fff]+$")
_STOPWORDS = {
    "的", "了", "是", "在", "和", "与", "及", "对", "我", "你", "他", "她", "它",
    "吗", "呢", "吧", "啊", "呀", "这", "那", "有", "没有", "怎么", "如何", "什么",
    "the", "a", "an", "is", "are", "to", "of", "and", "in", "on", "for",
}


def tokenize(text: str) -> list[str]:
    """中英文混合 BM25 分词。"""
    text = (text or "").lower().strip()
    if not text:
        return []
    tokens: list[str] = []
    for match in _TOKEN_PATTERN.finditer(text):
        piece = match.group(0)
        if _CJK_PATTERN.match(piece):
            if len(piece) == 1:
                tokens.append(piece)
            else:
                tokens.extend(piece[index : index + 2] for index in range(len(piece) - 1))
        elif len(piece) > 1:
            tokens.append(piece)
    return [token for token in tokens if token not in _STOPWORDS]


class BM25Retriever:
    """BM25 关键词检索器。"""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._chunks: list[dict[str, Any]] = []
        self._term_freqs: list[Counter[str]] = []
        self._doc_lengths: list[int] = []
        self._doc_freqs: Counter[str] = Counter()
        self._avg_length: float = 0.0
        self._ready = False

    # ------------------------------------------------------------------ 索引
    def fit(self, chunks: list[dict[str, Any]]) -> None:
        """构建 BM25 索引。"""
        self._chunks = list(chunks or [])
        self._term_freqs = []
        self._doc_lengths = []
        self._doc_freqs = Counter()
        for chunk in self._chunks:
            tokens = tokenize(chunk.get("index_text") or chunk.get("content", ""))
            freqs = Counter(tokens)
            self._term_freqs.append(freqs)
            self._doc_lengths.append(len(tokens))
            for term in freqs:
                self._doc_freqs[term] += 1
        total_length = sum(self._doc_lengths)
        self._avg_length = total_length / len(self._chunks) if self._chunks else 0.0
        self._ready = bool(self._chunks)
        logger.info("BM25 索引完成: %s 个文本块", len(self._chunks))

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def size(self) -> int:
        return len(self._chunks)

    # ------------------------------------------------------------------ 检索
    def search(self, query: str, top_k: int = 10) -> list[dict[str, Any]]:
        """检索与 query 最相关的文本块。"""
        if not self._ready or not query.strip():
            return []
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        total_docs = len(self._chunks)
        scores: list[tuple[int, float]] = []
        for index, freqs in enumerate(self._term_freqs):
            score = 0.0
            doc_length = self._doc_lengths[index]
            for token in query_tokens:
                frequency = freqs.get(token, 0)
                if not frequency:
                    continue
                doc_freq = self._doc_freqs.get(token, 0)
                idf = math.log(1 + (total_docs - doc_freq + 0.5) / (doc_freq + 0.5))
                denominator = frequency + self.k1 * (
                    1 - self.b + self.b * (doc_length / self._avg_length if self._avg_length else 0)
                )
                score += idf * (frequency * (self.k1 + 1)) / denominator
            if score > 0:
                scores.append((index, score))
        scores.sort(key=lambda item: item[1], reverse=True)
        results: list[dict[str, Any]] = []
        max_score = scores[0][1] if scores else 0.0
        for index, score in scores[:top_k]:
            chunk = self._chunks[index]
            results.append(
                {
                    "chunk_id": chunk.get("chunk_id"),
                    "doc_id": chunk.get("doc_id"),
                    "content": chunk.get("content", ""),
                    "metadata": dict(chunk.get("metadata") or {}),
                    "source": (chunk.get("metadata") or {}).get("source", "knowledge"),
                    "score": round(score / max_score, 4) if max_score else 0.0,
                    "raw_score": round(score, 4),
                    "retriever": "bm25",
                }
            )
        return results
