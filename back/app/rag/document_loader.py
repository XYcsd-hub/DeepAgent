"""RAG 文档加载：知识目录、documents.json 注册表与上传文件管理。

文档统一持久化为 ``{settings.knowledge_path}/documents.json``：
``{"version": 1, "updated_at": ..., "documents": [ {doc_id, title, source,
content_type, metadata, chunk_count, characters, created_at, chunks: [...]} ]}``

实现了四个核心功能：
1. 目录管理：确保知识库根目录与上传子目录存在。
2. 注册表读写：读取文档列表，保存时采用临时文件替换实现原子写入。
3. 上传文件管理：列出上传文件、清洗文件名并落盘保存。
4. 文本读取与文档组装：按多种编码尝试读取文件，并构建标准文档记录结构。

核心流程：
1. 目录与路径初始化（DocumentLoader.__init__ / ensure_dirs）
确定知识库存储位置
设置 base_path、registry_file（documents.json）与 upload_dir，ensure_dirs 创建知识库目录与上传子目录。

2. 注册表读取（DocumentLoader.load_registry）
加载文档列表
文件不存在或解析失败时返回空列表并告警，兼容 {"documents": [...]} 与直接列表两种格式，过滤非字典项。

3. 注册表原子写入（DocumentLoader.save_registry）
持久化文档列表
组装含 version、updated_at、documents 的载荷，先写入 .json.tmp 临时文件再替换目标文件。

4. 上传文件管理（list_uploaded_files / save_upload / _safe_filename）
管理知识库上传文件
list_uploaded_files 按修改时间倒序列出文件；save_upload 清洗文件名并追加 8 位 uuid 前缀后落盘返回路径。

5. 文本读取与文档组装（read_text_file / build_document）
读取文本并构造记录
read_text_file 依次尝试 UTF-8、utf-8-sig、GBK 解码并忽略非法字符兜底；build_document 组装含 doc_id、元数据、块与时间戳的文档记录。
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

# 注册表结构版本号
REGISTRY_VERSION = 1


# 文档加载器
class DocumentLoader:
    """负责知识库目录、注册表读写与上传文件落盘。"""

    # ---- 初始化知识库路径、注册表文件与上传目录
    def __init__(self, base_path: str | Path | None = None) -> None:
        self.base_path = Path(base_path) if base_path else Path(settings.knowledge_path)
        self.registry_file = self.base_path / "documents.json"
        self.upload_dir = self.base_path / "uploads"

    # ------------------------------------------------------------------ 目录
    # 确保知识库目录与上传目录存在
    def ensure_dirs(self) -> None:
        """确保知识库目录与上传目录存在。"""
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    # 判断注册表是否已存在
    def exists(self) -> bool:
        """注册表文件是否存在（用于判断是否首次初始化）。"""
        return self.registry_file.exists()

    # ------------------------------------------------------------------ 注册表
    # 读取文档注册表
    def load_registry(self) -> list[dict[str, Any]]:
        """读取文档注册表；文件损坏时返回空列表并记录告警。"""
        if not self.registry_file.exists():
            return []
        try:
            raw = json.loads(self.registry_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("读取知识库注册表失败: %s", exc)
            return []
        # 兼容 {"documents": [...]} 与直接保存列表两种历史格式
        documents = raw.get("documents", []) if isinstance(raw, dict) else raw
        if not isinstance(documents, list):
            return []
        return [item for item in documents if isinstance(item, dict)]

    # 原子写入文档注册表
    def save_registry(self, documents: list[dict[str, Any]]) -> None:
        """持久化文档注册表（原子写入，避免中断损坏文件）。"""
        self.ensure_dirs()
        payload = {
            "version": REGISTRY_VERSION,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "documents": documents,
        }
        # 先写入临时文件，再替换目标文件，降低写入中断导致文件损坏的风险
        temp_file = self.registry_file.with_suffix(".json.tmp")
        temp_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temp_file.replace(self.registry_file)

    # ------------------------------------------------------------------ 文件
    # 列出上传目录下的文件（按修改时间倒序）
    def list_uploaded_files(self) -> list[Path]:
        """列出上传目录下的所有文件。"""
        if not self.upload_dir.exists():
            return []
        return sorted(
            (item for item in self.upload_dir.iterdir() if item.is_file()),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )

    # 保存上传文件并返回落盘路径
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

    # 尝试多种编码读取文本文件
    def read_text_file(self, path: str | Path) -> str:
        """按 UTF-8 / GBK 顺序尝试读取文本文件。"""
        file_path = Path(path)
        for encoding in ("utf-8", "utf-8-sig", "gbk"):
            try:
                return file_path.read_text(encoding=encoding)
            except UnicodeDecodeError:
                continue
        # 兜底：忽略无法解码的字符
        return file_path.read_text(encoding="utf-8", errors="ignore")

    # 组装一条文档记录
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

    # 清洗文件名：替换非法字符并去除路径部分
    @staticmethod
    def _safe_filename(filename: str) -> str:
        name = re.sub(r"[\\/:*?\"<>|]", "_", filename or "upload.txt")
        name = name.split("/")[-1].split("\\")[-1].strip() or "upload.txt"
        return name[:120]
