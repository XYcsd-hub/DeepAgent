"""RAG 知识库包：文档加载 / 解析 / 切分 / 向量化 / 混合检索 / 上下文构建。

负责智能客服知识库的完整检索增强生成（RAG）链路：
1. 文档入库：加载上传文件、解析格式、切分文本块并持久化到注册表。
2. 向量化：使用确定性 hash 向量离线编码文本，写入向量库（Milvus 或内存降级）。
3. 混合检索：BM25 关键词召回 + 向量语义召回，经 RRF 融合与 reranker 重排。
4. 上下文构建：把最终检索结果拼装成带来源引用的提示词上下文。
5. 知识库管理：文档列表、删除重建索引与统计信息查询。

对外主要导出 ``rag_service`` 单例及各链路组件。

核心流程：
1. 文档入库（DocumentLoader / DocumentParser / TextSplitter）
解析并切分知识文档
DocumentLoader 负责目录与 documents.json 注册表读写，DocumentParser 解析文件，TextSplitter 切分为带重叠的文本块。

2. 向量化与存储（EmbeddingService / VectorStore）
编码文本并写入向量库
EmbeddingService 生成确定性 hash 向量，VectorStore 通过 CollectionManager 写入 Milvus，不可用时降级内存检索。

3. 混合召回（BM25Retriever / VectorRetriever / HybridRetriever）
双路检索候选文本块
BM25Retriever 做关键词召回，VectorRetriever 做向量召回，HybridRetriever 将两路结果交给 rrf_fuse 融合。

4. 重排与上下文构建（Reranker / ContextBuilder）
筛选结果并生成引用上下文
Reranker 按融合分数与查询覆盖率重排候选，ContextBuilder 把结果拼装为带来源引用的提示词上下文。

5. 统一服务导出（rag_service）
串联完整 RAG 链路
本模块统一导出 rag_service 单例以及各链路组件类与实例供上层复用。
"""

from __future__ import annotations

from app.rag.bm25_retriever import BM25Retriever
from app.rag.context_builder import ContextBuilder, context_builder
from app.rag.document_loader import DocumentLoader
from app.rag.document_parser import DocumentParser, document_parser
from app.rag.embedding import EmbeddingService, embedding_service
from app.rag.hybrid_retriever import HybridRetriever
from app.rag.rag_service import RAGService, rag_service
from app.rag.reranker import Reranker
from app.rag.rrf_fusion import rrf_fuse
from app.rag.text_splitter import TextSplitter
from app.rag.vector_retriever import VectorRetriever
from app.rag.vector_store import VectorStore

__all__ = [
    "RAGService",
    "rag_service",
    "DocumentLoader",
    "DocumentParser",
    "document_parser",
    "TextSplitter",
    "EmbeddingService",
    "embedding_service",
    "VectorStore",
    "BM25Retriever",
    "VectorRetriever",
    "HybridRetriever",
    "rrf_fuse",
    "Reranker",
    "ContextBuilder",
    "context_builder",
]
