"""RAG 文本向量化：确定性 hash 向量（离线可用，1024 维，归一化）。

设计目标：
- 不依赖远程 embedding 服务，保证无网络环境也能跑通检索链路；
- 对中文友好：中文按“单字 + 2-gram + 3-gram”切分，英文/数字按词切分；
- 相同文本永远得到相同向量，便于持久化与增量索引；
- 预留 ``embed_texts`` 接口，后续可替换为远程 embedding 模型。

核心功能：
1. tokenize：中英文混合分词并过滤停用词。
2. embed_text：基于 blake2b 哈希把词映射到固定维度向量，词频对数平滑后归一化。
3. embed_texts：批量编码接口，保持输入顺序。
4. cosine / similarity：计算向量余弦相似度或两段文本的相似度。
5. embed_cached：带 LRU 缓存的文本向量，供批量检索复用。

核心流程：
1. 维度初始化（EmbeddingService.__init__）
确定向量维度与模型名
读取参数或 settings.embedding_dim（默认 1024），非法维度回退 1024，生成模型名 hash-embedding-{dimension}。

2. 中英文分词（tokenize）
切分文本为特征词
英文/数字按词保留并过滤停用词，中文按单字、2-gram 与 3-gram 切分并过滤停用词。

3. 文本编码（embed_text）
生成确定性归一化向量
统计词频，用 blake2b 哈希将词映射到固定维度槽位并确定正负号，累加 1+log(count) 后做 L2 归一化并保留 6 位小数。

4. 相似度计算（cosine / similarity）
比较向量或文本
cosine 计算两个等长向量的余弦相似度，零向量或长度不一致返回 0；similarity 对两段文本编码后调用 cosine。

5. 批量与缓存（embed_texts / embed_cached）
提升批量编码效率
embed_texts 保持顺序批量编码，embed_cached 使用 lru_cache(maxsize=2048) 缓存文本向量并返回元组。
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from functools import lru_cache

from app.core.config import settings

logger = logging.getLogger(__name__)

# 提取英文/数字词与连续中文字段的匹配模式
_TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]+")
# 判断当前片段是否为纯中文
_CJK_PATTERN = re.compile(r"^[\u4e00-\u9fff]+$")
# 中英文停用词集合，分词后过滤以减少噪声
_STOPWORDS = {
    "的", "了", "是", "在", "和", "与", "及", "对", "我", "你", "他", "她", "它",
    "吗", "呢", "吧", "啊", "呀", "这", "那", "有", "没有", "怎么", "如何", "什么",
    "the", "a", "an", "is", "are", "to", "of", "and", "in", "on", "for",
}


# 确定性 hash 向量化服务
class EmbeddingService:
    """确定性 hash embedding 服务。"""

    # 初始化向量维度与模型名称（维度非法时回退 1024）
    def __init__(self, dimension: int | None = None) -> None:
        self.dimension = int(dimension or getattr(settings, "embedding_dim", 1024) or 1024)
        if self.dimension <= 0:
            self.dimension = 1024
        self.model_name = f"hash-embedding-{self.dimension}"

    # ------------------------------------------------------------------ 分词
    # 中英文混合分词：英文按词，中文按字 + 2-gram + 3-gram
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
    # 把文本编码为归一化的确定性向量
    def embed_text(self, text: str) -> list[float]:
        """把文本编码为归一化的确定性向量。"""
        vector = [0.0] * self.dimension
        tokens = self.tokenize(text)
        if not tokens:
            return vector
        # 统计每个词在文本中的出现次数
        counts: dict[str, int] = {}
        for token in tokens:
            counts[token] = counts.get(token, 0) + 1
        for token, count in counts.items():
            # 对词做哈希，映射到固定维度的某个槽位并确定正负号
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest, "big")
            index = value % self.dimension
            sign = 1.0 if (value >> 63) & 1 else -1.0
            # 词频做对数平滑，避免高频词主导向量
            vector[index] += sign * (1.0 + math.log(count))
        # 归一化为单位向量，方便后续用余弦相似度比较
        norm = math.sqrt(sum(item * item for item in vector))
        if norm == 0:
            return vector
        return [round(item / norm, 6) for item in vector]

    # 批量编码多段文本（保持顺序）
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """批量编码（保持顺序），便于后续替换为远程 embedding 批接口。"""
        return [self.embed_text(text) for text in texts]

    # 计算两个等长向量的余弦相似度
    @staticmethod
    def cosine(left: list[float], right: list[float]) -> float:
        """余弦相似度。"""
        if not left or not right or len(left) != len(right):
            return 0.0
        dot = sum(a * b for a, b in zip(left, right))
        norm_left = math.sqrt(sum(item * item for item in left))
        norm_right = math.sqrt(sum(item * item for item in right))
        # 任一向量为零向量时相似度记为 0
        if norm_left == 0 or norm_right == 0:
            return 0.0
        return dot / (norm_left * norm_right)

    # 计算两段文本的语义相似度
    def similarity(self, text_a: str, text_b: str) -> float:
        """两段文本的语义相似度。"""
        return self.cosine(self.embed_text(text_a), self.embed_text(text_b))


# 全局单例：默认向量化服务
embedding_service = EmbeddingService()


# 带缓存的文本向量（LRU 缓存，结果以元组返回避免被修改）
@lru_cache(maxsize=2048)
def embed_cached(text: str) -> tuple[float, ...]:
    """带缓存的文本向量（用于批量检索场景）。"""
    return tuple(embedding_service.embed_text(text))
