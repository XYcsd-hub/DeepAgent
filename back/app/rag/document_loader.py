"""RAG 文档加载：知识目录、documents.json 注册表与上传文件管理。

文档统一持久化为 ``{settings.knowledge_path}/documents.json``：
``{"version": 1, "updated_at": ..., "documents": [ {doc_id, title, source,
content_type, metadata, chunk_count, characters, created_at, chunks: [...]} ]}``
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

REGISTRY_VERSION = 1


class DocumentLoader:
    """负责知识库目录、注册表读写与上传文件落盘。"""

    def __init__(self, base_path: str | Path | None = None) -> None:
        self.base_path = Path(base_path) if base_path else Path(settings.knowledge_path)
        self.registry_file = self.base_path / "documents.json"
        self.upload_dir = self.base_path / "uploads"

    # ------------------------------------------------------------------ 目录
    def ensure_dirs(self) -> None:
        """确保知识库目录与上传目录存在。"""
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    def exists(self) -> bool:
        """注册表文件是否存在（用于判断是否首次初始化）。"""
        return self.registry_file.exists()

    # ------------------------------------------------------------------ 注册表
    def load_registry(self) -> list[dict[str, Any]]:
        """读取文档注册表；文件损坏时返回空列表并记录告警。"""
        if not self.registry_file.exists():
            return []
        try:
            raw = json.loads(self.registry_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("读取知识库注册表失败: %s", exc)
            return []
        documents = raw.get("documents", []) if isinstance(raw, dict) else raw
        if not isinstance(documents, list):
            return []
        return [item for item in documents if isinstance(item, dict)]

    def save_registry(self, documents: list[dict[str, Any]]) -> None:
        """持久化文档注册表（原子写入，避免中断损坏文件）。"""
        self.ensure_dirs()
        payload = {
            "version": REGISTRY_VERSION,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "documents": documents,
        }
        temp_file = self.registry_file.with_suffix(".json.tmp")
        temp_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temp_file.replace(self.registry_file)

    # ------------------------------------------------------------------ 文件
    def list_uploaded_files(self) -> list[Path]:
        """列出上传目录下的所有文件。"""
        if not self.upload_dir.exists():
            return []
        return sorted(
            (item for item in self.upload_dir.iterdir() if item.is_file()),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )

    def save_upload(self, filename: str, data: bytes) -> Path:
        """保存上传文件到知识目录，返回落盘路径。

        会清洗文件名（去除路径分隔符），并追加短 uuid 防止重名覆盖。
        """
        self.ensure_dirs()
        safe_name = self._safe_filename(filename)
        target = self.upload_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
        target.write_bytes(data)
        logger.info("知识文件已保存: %s (%s bytes)", target, len(data))
        return target

    def read_text_file(self, path: str | Path) -> str:
        """按 UTF-8 / GBK 顺序尝试读取文本文件。"""
        file_path = Path(path)
        for encoding in ("utf-8", "utf-8-sig", "gbk"):
            try:
                return file_path.read_text(encoding=encoding)
            except UnicodeDecodeError:
                continue
        return file_path.read_text(encoding="utf-8", errors="ignore")

    def build_document(
        self,
        *,
        title: str,
        source: str,
        text: str,
        content_type: str = "text",
        metadata: dict[str, Any] | None = None,
        chunks: list[dict[str, Any]] | None = None,
        doc_id: str | None = None,
    ) -> dict[str, Any]:
        """组装一条文档记录（写入注册表的结构）。"""
        return {
            "doc_id": doc_id or uuid.uuid4().hex[:12],
            "title": title,
            "source": source,
            "content_type": content_type,
            "metadata": metadata or {},
            "chunk_count": len(chunks or []),
            "characters": len(text),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "chunks": chunks or [],
        }

    @staticmethod
    def _safe_filename(filename: str) -> str:
        name = re.sub(r"[\\/:*?\"<>|]", "_", filename or "upload.txt")
        name = name.split("/")[-1].split("\\")[-1].strip() or "upload.txt"
        return name[:120]
