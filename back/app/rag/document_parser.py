"""RAG 文档解析：把 txt / md / json / csv / docx 文件解析为纯文本。

全部使用标准库实现（docx 通过 zipfile + XML 解析），不依赖第三方解析库；
PDF 等二进制格式会返回空文本并给出告警，由调用方决定是否跳过。
"""

from __future__ import annotations

import csv
import io
import json
import logging
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

logger = logging.getLogger(__name__)

TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".log", ".text"}
JSON_EXTENSIONS = {".json", ".jsonl"}
CSV_EXTENSIONS = {".csv", ".tsv"}
DOCX_EXTENSIONS = {".docx"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | JSON_EXTENSIONS | CSV_EXTENSIONS | DOCX_EXTENSIONS


class DocumentParser:
    """文件解析器：统一输出 ``{"text", "title", "metadata", "warnings"}``。"""

    def parse_file(self, path: str | Path) -> dict[str, Any]:
        """解析本地文件。"""
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")
        data = file_path.read_bytes()
        parsed = self.parse_bytes(data, file_path.name)
        parsed["metadata"].setdefault("filename", file_path.name)
        parsed["metadata"].setdefault("file_size", len(data))
        return parsed

    def parse_bytes(self, data: bytes, filename: str = "") -> dict[str, Any]:
        """解析字节内容。"""
        suffix = Path(filename).suffix.lower()
        title = Path(filename).stem or "未命名文档"
        warnings: list[str] = []
        if suffix in DOCX_EXTENSIONS:
            text = self._parse_docx(data, warnings)
        elif suffix in JSON_EXTENSIONS:
            text = self._parse_json(data, warnings)
        elif suffix in CSV_EXTENSIONS:
            text = self._parse_csv(data, suffix)
        elif suffix == ".pdf":
            text = ""
            warnings.append("暂不支持 PDF 二进制解析，请转为 txt/md 后上传")
        else:
            text = self._decode_text(data)
        if not text.strip():
            warnings.append("解析结果为空")
        return {
            "text": text,
            "title": title,
            "metadata": {"content_type": suffix.lstrip(".") or "text"},
            "warnings": warnings,
        }

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _decode_text(data: bytes) -> str:
        for encoding in ("utf-8", "utf-8-sig", "gbk"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="ignore")

    def _parse_json(self, data: bytes, warnings: list[str]) -> str:
        raw = self._decode_text(data).strip()
        if not raw:
            return ""
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            warnings.append(f"JSON 解析失败: {exc}")
            return raw
        lines: list[str] = []

        def walk(node: Any, prefix: str = "") -> None:
            if isinstance(node, dict):
                for key, value in node.items():
                    walk(value, f"{prefix}{key}: " if not isinstance(value, (dict, list)) else f"{prefix}{key}.")
            elif isinstance(node, list):
                for index, value in enumerate(node):
                    walk(value, f"{prefix}[{index}].")
            elif node is not None:
                lines.append(f"{prefix}{node}")

        walk(payload)
        return "\n".join(lines) or raw

    def _parse_csv(self, data: bytes, suffix: str) -> str:
        raw = self._decode_text(data)
        delimiter = "\t" if suffix == ".tsv" else ","
        try:
            reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
            rows = [row for row in reader if any(cell.strip() for cell in row)]
        except csv.Error:
            return raw
        if not rows:
            return ""
        header = rows[0]
        lines: list[str] = []
        for row in rows[1:]:
            pairs = [
                f"{header[index] if index < len(header) else f'列{index}'}: {cell}"
                for index, cell in enumerate(row)
            ]
            lines.append("；".join(pairs))
        return "\n".join(lines) or "；".join(header)

    def _parse_docx(self, data: bytes, warnings: list[str]) -> str:
        """通过 zipfile 读取 word/document.xml，提取段落文本。"""
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                xml_bytes = archive.read("word/document.xml")
        except (KeyError, zipfile.BadZipFile) as exc:
            warnings.append(f"DOCX 解析失败: {exc}")
            return ""
        try:
            root = ElementTree.fromstring(xml_bytes)
        except ElementTree.ParseError as exc:
            warnings.append(f"DOCX XML 解析失败: {exc}")
            return ""
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs: list[str] = []
        for paragraph in root.iter(f"{namespace}p"):
            texts = [
                node.text or ""
                for node in paragraph.iter(f"{namespace}t")
                if node.text
            ]
            if texts:
                paragraphs.append("".join(texts))
        return "\n".join(paragraphs)


document_parser = DocumentParser()
