"""RAG 统一服务：文档入库、混合检索、上下文构建与知识库管理。

检索链路：BM25（关键词）+ 向量（语义）→ RRF 融合 → reranker 重排 → context_builder。
文档与块持久化到 ``settings.knowledge_path/documents.json``，向量写入 Milvus；
Milvus 不可用时 ``CollectionManager`` 自动降级为进程内向量检索，并支持从
``documents.json`` 重建索引，保证重启后仍可检索。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.rag.bm25_retriever import BM25Retriever
from app.rag.context_builder import ContextBuilder
from app.rag.document_loader import DocumentLoader
from app.rag.document_parser import DocumentParser
from app.rag.embedding import EmbeddingService, embedding_service
from app.rag.hybrid_retriever import HybridRetriever
from app.rag.reranker import Reranker
from app.rag.text_splitter import TextSplitter, default_splitter
from app.rag.vector_retriever import VectorRetriever
from app.rag.vector_store import VectorStore, vector_store

logger = logging.getLogger(__name__)

# 首次初始化时写入知识库的内置文档（离线也能演示政策/FAQ 检索）
DEFAULT_DOCUMENTS: list[dict[str, str]] = [
    {
        "title": "七天无理由退货政策",
        "type": "policy",
        "category": "退货",
        "content": (
            "自商品签收之日起 7 个自然日内，商品保持完好、不影响二次销售的情况下，客户可申请无理由退货。"
            "定制类、生鲜类、已激活的数码产品、拆封的贴身用品不支持无理由退货。"
            "黄金会员退货免运费，其他会员需自行承担退回运费。"
        ),
    },
    {
        "title": "退款到账时效",
        "type": "policy",
        "category": "退款",
        "content": (
            "退款审核通过后 1 个工作日内原路退回。支付宝/微信支付通常 1-3 个工作日到账，"
            "银行卡 3-7 个工作日到账。若超时未到账，请提供退款单号联系人工客服核查。"
            "退款金额按实付金额计算，优惠券与积分抵扣部分不退还现金。"
        ),
    },
    {
        "title": "物流异常赔付标准",
        "type": "policy",
        "category": "物流",
        "content": (
            "快件超过承诺时效 48 小时未更新物流信息，视为物流异常。经核实后可按订单实付金额的 5%-10% 发放补偿"
            "（最高 50 元），或提供等值优惠券；因物流原因导致的商品损坏可全额退款或补发。"
        ),
    },
    {
        "title": "订单修改与取消规则",
        "type": "policy",
        "category": "订单",
        "content": (
            "未发货订单可修改收货地址、联系电话、发票信息，也可直接取消并全额退款；"
            "已发货订单无法修改地址，可联系快递改派或申请拒收后退款；已签收订单需走退货流程。"
            "订单取消后，优惠券在有效期内自动返还。"
        ),
    },
    {
        "title": "会员等级与权益",
        "type": "policy",
        "category": "会员",
        "content": (
            "会员分为普通、白银、黄金、铂金四个等级，按累计消费金额自动升级。"
            "黄金会员享 95 折、全场包邮、专属客服和退货免运费；铂金会员享 9 折、专属客户经理、极速退款。"
            "积分可在下单时抵现，100 积分抵 1 元。"
        ),
    },
    {
        "title": "工单处理时效承诺",
        "type": "policy",
        "category": "工单",
        "content": (
            "普通工单 24 小时内响应，高优先级工单 4 小时内响应，紧急工单 1 小时内响应。"
            "工单处理过程会同步到会话中，客户可在“我的工单”查看进度。"
        ),
    },
    {
        "title": "如何修改收货地址？",
        "type": "faq",
        "category": "订单",
        "content": (
            "订单未发货时可在订单详情页点击“修改地址”，或把新地址发给客服由客服修改；"
            "已发货时无法直接修改，建议联系快递改派，或拒收后重新下单。"
        ),
    },
    {
        "title": "退款多久能到账？",
        "type": "faq",
        "category": "退款",
        "content": "审核通过后 1 个工作日内原路退回，支付宝/微信一般 1-3 个工作日，银行卡 3-7 个工作日。",
    },
    {
        "title": "物流信息一直不更新怎么办？",
        "type": "faq",
        "category": "物流",
        "content": "物流超过 48 小时未更新可判定为异常，客服会联系快递核实；确认丢件可全额退款或补发。",
    },
    {
        "title": "如何联系人工客服？",
        "type": "faq",
        "category": "服务",
        "content": "在对话中输入“转人工”，或拨打客服热线 400-800-1234（9:00-21:00），黄金及以上会员享专属通道。",
    },
    {
        "title": "会员等级如何提升？",
        "type": "faq",
        "category": "会员",
        "content": "按累计消费金额自动升级：满 2000 元升白银，满 10000 元升黄金，满 30000 元升铂金。",
    },
    {
        "title": "订单可以取消吗？",
        "type": "faq",
        "category": "订单",
        "content": "未发货订单可随时取消并全额退款；已发货订单可拒收后退款；已签收订单需申请退货。",
    },
    {
        "title": "支持开发票吗？",
        "type": "faq",
        "category": "发票",
        "content": "支持电子普通发票和增值税专用发票，可在订单详情页申请，1-3 个工作日开具并发送到邮箱。",
    },
]


class RAGService:
    """RAG 统一服务（进程内单例）。"""

    def __init__(
        self,
        loader: DocumentLoader | None = None,
        splitter: TextSplitter | None = None,
        embedder: EmbeddingService | None = None,
        store: VectorStore | None = None,
    ) -> None:
        self.loader = loader or DocumentLoader()
        self.parser = DocumentParser()
        self.splitter = splitter or default_splitter()
        self.embedding = embedder or embedding_service
        self.vector_store = store or vector_store
        self.bm25 = BM25Retriever()
        self.vector_retriever = VectorRetriever(self.vector_store)
        self.hybrid = HybridRetriever(self.bm25, self.vector_retriever)
        self.reranker = Reranker()
        self.context_builder = ContextBuilder()
        self._lock = threading.RLock()
        self._loaded = False
        self._documents: list[dict[str, Any]] = []
        self._chunks: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ 索引
    def _ensure_index(self) -> None:
        with self._lock:
            if self._loaded:
                return
            try:
                if not self.loader.exists():
                    self._seed_defaults_locked()
                self._reload_locked()
            except Exception as exc:  # pragma: no cover - 文件系统异常
                logger.warning("RAG 索引初始化失败: %s", exc)
                self._documents = []
                self._chunks = []
            self._loaded = True

    def _reload_locked(self) -> None:
        self._documents = self.loader.load_registry()
        chunks: list[dict[str, Any]] = []
        for document in self._documents:
            doc_id = document.get("doc_id")
            title = document.get("title", "")
            source = document.get("source", "knowledge")
            for chunk in document.get("chunks") or []:
                content = chunk.get("content", "")
                if not content:
                    continue
                metadata = dict(chunk.get("metadata") or {})
                metadata.setdefault("title", title)
                metadata.setdefault("source", source)
                metadata.setdefault("doc_id", doc_id)
                chunks.append(
                    {
                        "chunk_id": chunk.get("chunk_id") or f"{doc_id}:{chunk.get('chunk_index', 0)}",
                        "doc_id": doc_id,
                        "content": content,
                        "index_text": f"{title} {content}",
                        "metadata": metadata,
                    }
                )
        self._chunks = chunks
        self.bm25.fit(chunks)
        self._restore_vectors(chunks)

    def _restore_vectors(self, chunks: list[dict[str, Any]]) -> None:
        """向量库为空或数量不一致时，从注册表重建向量索引。"""
        try:
            current = self.vector_store.count()
        except Exception:  # pragma: no cover
            current = 0
        if not chunks:
            if current:
                self.vector_store.reset()
            return
        if current == len(chunks):
            return
        logger.info("重建向量索引: 注册表 %s 块 / 向量库 %s 条", len(chunks), current)
        self.vector_store.reset()
        self.vector_store.add_chunks(chunks)

    def _seed_defaults_locked(self) -> None:
        logger.info("首次初始化知识库，写入 %s 条内置文档", len(DEFAULT_DOCUMENTS))
        for item in DEFAULT_DOCUMENTS:
            try:
                self._ingest_locked(
                    item["content"],
                    {
                        "title": item["title"],
                        "type": item["type"],
                        "category": item["category"],
                        "source": "builtin",
                    },
                )
            except Exception as exc:  # pragma: no cover
                logger.warning("内置文档写入失败（%s）: %s", item.get("title"), exc)

    # ------------------------------------------------------------------ 入库
    def ingest_text(
        self, text: str, metadata: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """写入一段文本知识。"""
        with self._lock:
            self._ensure_index()
            return self._ingest_locked(text, metadata)

    def _ingest_locked(
        self, text: str, metadata: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        metadata = dict(metadata or {})
        text = (text or "").strip()
        if not text:
            return {
                "ingested": False,
                "message": "文本内容为空，未写入知识库。",
                "doc_id": None,
                "chunk_count": 0,
            }
        title = str(metadata.pop("title", "") or "").strip()
        if not title:
            first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
            title = first_line[:40] or "未命名知识"
        source = str(metadata.get("source") or metadata.get("filename") or "text")
        doc_type = str(metadata.get("type") or "policy")
        category = str(metadata.get("category") or "")
        # 先生成文档 ID，保证块 ID 稳定
        import uuid

        doc_id = uuid.uuid4().hex[:12]
        chunk_metadata = {
            "title": title,
            "source": source,
            "type": doc_type,
            "category": category,
            **{key: value for key, value in metadata.items() if key not in {"title", "source", "type", "category"}},
        }
        chunks: list[dict[str, Any]] = []
        for index, content in enumerate(self.splitter.split_text(text)):
            chunks.append(
                {
                    "chunk_id": f"{doc_id}:{index}",
                    "doc_id": doc_id,
                    "chunk_index": index,
                    "content": content,
                    "index_text": f"{title} {content}",
                    "metadata": dict(chunk_metadata),
                }
            )
        document = self.loader.build_document(
            title=title,
            source=source,
            text=text,
            content_type=str(metadata.get("content_type") or "text"),
            metadata=chunk_metadata,
            chunks=[
                {
                    "chunk_id": chunk["chunk_id"],
                    "chunk_index": chunk["chunk_index"],
                    "content": chunk["content"],
                    "metadata": chunk["metadata"],
                }
                for chunk in chunks
            ],
            doc_id=doc_id,
        )
        self._documents.append(document)
        self.loader.save_registry(self._documents)
        self._chunks.extend(chunks)
        self.bm25.fit(self._chunks)
        vector_ids = self.vector_store.add_chunks(chunks)
        return {
            "ingested": True,
            "doc_id": doc_id,
            "title": title,
            "source": source,
            "type": doc_type,
            "category": category,
            "characters": len(text),
            "chunk_count": len(chunks),
            "created_at": document["created_at"],
            "chunks": [
                {
                    "chunk_index": chunk["chunk_index"],
                    "content": chunk["content"],
                    "vector_id": (
                        vector_ids[index] if index < len(vector_ids) else None
                    ),
                }
                for index, chunk in enumerate(chunks)
            ],
        }

    def ingest_file(
        self, path: str | Path, metadata: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """解析并写入本地文件（txt/md/json/csv/docx）。"""
        file_path = Path(path)
        try:
            parsed = self.parser.parse_file(file_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("知识文件解析失败: %s", exc)
            return {
                "ingested": False,
                "message": f"文件解析失败: {exc}",
                "doc_id": None,
                "chunk_count": 0,
            }
        merged = dict(parsed.get("metadata") or {})
        merged.update(metadata or {})
        merged.setdefault("filename", file_path.name)
        merged["content_type"] = merged.get("content_type") or file_path.suffix.lstrip(".") or "text"
        merged.setdefault("source", file_path.name)
        merged["title"] = (metadata or {}).get("title") or parsed.get("title") or file_path.stem
        text = parsed.get("text", "")
        result = self.ingest_text(text, merged)
        result["warnings"] = parsed.get("warnings", [])
        result["filename"] = file_path.name
        result["text"] = text
        return result

    # ------------------------------------------------------------------ 检索
    def search(
        self,
        query: str,
        top_k: int | None = None,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """混合检索，返回 ``[{content, score, metadata, source}]``。"""
        query = (query or "").strip()
        if not query:
            return []
        with self._lock:
            self._ensure_index()
            chunks = list(self._chunks)
        if not chunks:
            return []
        top_k = int(top_k or getattr(settings, "rag_top_k", 3) or 3)
        top_k = max(1, min(top_k, 20))
        candidate_k = max(int(getattr(settings, "rag_candidate_k", 10) or 10), top_k * 3)
        try:
            candidates = self.hybrid.retrieve(query, chunks, top_k=candidate_k)
        except Exception as exc:  # pragma: no cover
            logger.warning("混合检索失败: %s", exc)
            candidates = []
        if filters:
            candidates = [
                item
                for item in candidates
                if all(
                    str((item.get("metadata") or {}).get(key, "")) == str(value)
                    for key, value in filters.items()
                )
            ]
        if not candidates:
            return []
        reranked = self.reranker.rerank(query, candidates, top_k=top_k)
        results: list[dict[str, Any]] = []
        seen_contents: set[str] = set()
        for item in reranked:
            metadata = dict(item.get("metadata") or {})
            content = item.get("content", "")
            signature = "".join(str(content).split())[:300]
            if signature and signature in seen_contents:
                continue  # 去掉重复入库的同一段内容
            seen_contents.add(signature)
            results.append(
                {
                    "content": item.get("content", ""),
                    "score": round(float(item.get("score", 0.0)), 4),
                    "metadata": metadata,
                    "source": item.get("source") or metadata.get("source") or "knowledge",
                    "doc_id": item.get("doc_id") or metadata.get("doc_id"),
                    "chunk_id": item.get("chunk_id"),
                }
            )
        return results

    def build_context(
        self, query: str, results: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """构建检索上下文（供 Agent 提示词使用）。"""
        return self.context_builder.build(query, results if results is not None else self.search(query))

    # ------------------------------------------------------------------ 管理
    def list_documents(self) -> list[dict[str, Any]]:
        """列出知识库文档（不含正文与块内容）。"""
        with self._lock:
            self._ensure_index()
            documents = list(self._documents)
        items: list[dict[str, Any]] = []
        for document in documents:
            metadata = document.get("metadata") or {}
            items.append(
                {
                    "doc_id": document.get("doc_id"),
                    "title": document.get("title"),
                    "source": document.get("source"),
                    "content_type": document.get("content_type"),
                    "type": metadata.get("type"),
                    "category": metadata.get("category"),
                    "filename": metadata.get("filename"),
                    "chunk_count": document.get("chunk_count", 0),
                    "characters": document.get("characters", 0),
                    "created_at": document.get("created_at"),
                }
            )
        items.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return items

    def delete_document(self, doc_id: str) -> bool:
        """删除文档并重建索引。"""
        with self._lock:
            self._ensure_index()
            remaining = [
                document for document in self._documents if document.get("doc_id") != doc_id
            ]
            if len(remaining) == len(self._documents):
                return False
            self._documents = remaining
            self.loader.save_registry(self._documents)
            self._reload_locked()
            logger.info("已删除知识文档: %s", doc_id)
            return True

    def stats(self) -> dict[str, Any]:
        """知识库统计信息。"""
        with self._lock:
            self._ensure_index()
            documents = list(self._documents)
            chunk_count = len(self._chunks)
        try:
            vector_count = self.vector_store.count()
        except Exception:  # pragma: no cover
            vector_count = 0
        last_updated = max(
            (str(document.get("created_at") or "") for document in documents),
            default="",
        )
        return {
            "document_count": len(documents),
            "chunk_count": chunk_count,
            "vector_count": vector_count,
            "embedding_dim": self.embedding.dimension,
            "embedding_model": self.embedding.model_name,
            "knowledge_path": str(self.loader.base_path),
            "registry_file": str(self.loader.registry_file),
            "bm25_ready": self.bm25.ready,
            "last_updated": last_updated or datetime.now(timezone.utc).isoformat(),
            "retrieval": "bm25 + vector + rrf + rerank",
        }

    def reload(self) -> dict[str, Any]:
        """强制从磁盘重新加载知识库。"""
        with self._lock:
            self._reload_locked()
            self._loaded = True
        return self.stats()


rag_service = RAGService()
