"""RAG 文本向量化：确定性 hash 向量（离线可用，1024 维，归一化）。

设计目标：
- 不依赖远程 embedding 服务，保证无网络环境也能跑通检索链路；
- 对中文友好：中文按“单字 + 2-gram + 3-gram”切分，英文/数字按词切分；
- 相同文本永远得到相同向量，便于持久化与增量索引；
- 预留 ``embed_texts`` 接口，后续可替换为远程 embedding 模型。
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from functools import lru_cache

from app.core.config import settings

logger = logging.getLogger(__name__)

_TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]+")
_CJK_PATTERN = re.compile(r"^[\u4e00-\u9fff]+$")
_STOPWORDS = {
    "的", "了", "是", "在", "和", "与", "及", "对", "我", "你", "他", "她", "它",
    "吗", "呢", "吧", "啊", "呀", "这", "那", "有", "没有", "怎么", "如何", "什么",
    "the", "a", "an", "is", "are", "to", "of", "and", "in", "on", "for",
}


class EmbeddingService:
    """确定性 hash embedding 服务。"""

    def __init__(self, dimension: int | None = None) -> None:
        self.dimension = int(dimension or getattr(settings, "embedding_dim", 1024) or 1024)
        if self.dimension <= 0:
            self.dimension = 1024
        self.model_name = f"hash-embedding-{self.dimension}"

    # ------------------------------------------------------------------ 分词
    def tokenize(self, text: str) -> list[str]:
        """中英文混合分词：英文按词，中文按字 + 2-gram + 3-gram。"""
        text = (text or "").lower().strip()
        if not text:
            return []
        tokens: list[str] = []
        for match in _TOKEN_PATTERN.finditer(text):
            piece = match.group(0)
            if _CJK_PATTERN.match(piece):
                if len(piece) == 1:
                    tokens.append(piece)
                    continue
                # 中文以 2-gram / 3-gram 为主，减少单字带来的检索噪声
                tokens.extend(piece[index : index + 2] for index in range(len(piece) - 1))
                tokens.extend(piece[index : index + 3] for index in range(len(piece) - 2))
            elif piece not in _STOPWORDS and len(piece) > 1:
                tokens.append(piece)
        return [token for token in tokens if token not in _STOPWORDS]

    # ------------------------------------------------------------------ 向量
    def embed_text(self, text: str) -> list[float]:
        """把文本编码为归一化的确定性向量。"""
        vector = [0.0] * self.dimension
        tokens = self.tokenize(text)
        if not tokens:
            return vector
        counts: dict[str, int] = {}
        for token in tokens:
            counts[token] = counts.get(token, 0) + 1
        for token, count in counts.items():
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest, "big")
            index = value % self.dimension
            sign = 1.0 if (value >> 63) & 1 else -1.0
            # 词频做对数平滑，避免高频词主导向量
            vector[index] += sign * (1.0 + math.log(count))
        norm = math.sqrt(sum(item * item for item in vector))
        if norm == 0:
            return vector
        return [round(item / norm, 6) for item in vector]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """批量编码（保持顺序），便于后续替换为远程 embedding 批接口。"""
        return [self.embed_text(text) for text in texts]

    @staticmethod
    def cosine(left: list[float], right: list[float]) -> float:
        """余弦相似度。"""
        if not left or not right or len(left) != len(right):
            return 0.0
        dot = sum(a * b for a, b in zip(left, right))
        norm_left = math.sqrt(sum(item * item for item in left))
        norm_right = math.sqrt(sum(item * item for item in right))
        if norm_left == 0 or norm_right == 0:
            return 0.0
        return dot / (norm_left * norm_right)

    def similarity(self, text_a: str, text_b: str) -> float:
        """两段文本的语义相似度。"""
        return self.cosine(self.embed_text(text_a), self.embed_text(text_b))


embedding_service = EmbeddingService()


@lru_cache(maxsize=2048)
def embed_cached(text: str) -> tuple[float, ...]:
    """带缓存的文本向量（用于批量检索场景）。"""
    return tuple(embedding_service.embed_text(text))
