"""RAG 文档解析：把 txt / md / json / csv / docx 文件解析为纯文本。

全部使用标准库实现（docx 通过 zipfile + XML 解析），不依赖第三方解析库；
PDF 等二进制格式会返回空文本并给出告警，由调用方决定是否跳过。

核心功能：
1. parse_file：读取本地文件字节，补充文件名与文件大小元数据。
2. parse_bytes：按扩展名分发到对应解析器，统一返回文本、标题、元数据与告警。
3. _decode_text：按 UTF-8 / GBK 等编码顺序尝试解码字节。
4. _parse_json / _parse_csv / _parse_docx：分别把 JSON、CSV/TSV 与 DOCX 转成纯文本。

核心流程：
1. 文件读取入口（parse_file）
读取本地文件字节
检查文件存在后读取全部字节，调用 parse_bytes 解析并补充 filename 与 file_size 元数据。

2. 按扩展名分发（parse_bytes）
选择对应解析器
按文件名后缀分发到 DOCX、JSON、CSV/TSV 解析器，PDF 返回空文本并告警，其余走文本解码，空结果补充告警并返回 text、title、metadata、warnings。

3. 文本解码（_decode_text）
多编码兼容解码
依次尝试 UTF-8、utf-8-sig、GBK 解码字节，均失败时以 UTF-8 忽略非法字符兜底。

4. JSON 解析（_parse_json）
展平嵌套结构
解析 JSON 失败时告警并返回原文，成功则递归遍历键路径与列表下标，拼接为逐行可检索文本。

5. CSV 解析（_parse_csv）
表格转文本
按后缀选择制表符或逗号分隔，过滤空行，以首行为表头将后续每行拼成“列名: 值”文本。

6. DOCX 解析（_parse_docx）
提取段落文本
通过 zipfile 读取 word/document.xml，用 ElementTree 解析并拼接每个 w:p 段落内的 w:t 文本节点，失败时记录告警并返回空串。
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

# 纯文本类扩展名集合
TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".log", ".text"}
# JSON 类扩展名集合
JSON_EXTENSIONS = {".json", ".jsonl"}
# CSV/TSV 表格类扩展名集合
CSV_EXTENSIONS = {".csv", ".tsv"}
# DOCX 扩展名集合
DOCX_EXTENSIONS = {".docx"}
# 支持解析的全部扩展名集合
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | JSON_EXTENSIONS | CSV_EXTENSIONS | DOCX_EXTENSIONS


# 文件解析器：统一把各类文件转为纯文本
class DocumentParser:
    """文件解析器：统一输出 ``{"text", "title", "metadata", "warnings"}``。"""

    # 解析本地文件并补充文件名与文件大小
    def parse_file(self, path: str | Path) -> dict[str, Any]:
        """解析本地文件。"""
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")
        # 读取全部字节后交给通用字节解析逻辑
        data = file_path.read_bytes()
        parsed = self.parse_bytes(data, file_path.name)
        # 补充默认元数据，便于后续入库记录来源
        parsed["metadata"].setdefault("filename", file_path.name)
        parsed["metadata"].setdefault("file_size", len(data))
        return parsed

    # 按扩展名选择解析器解析字节内容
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
            # PDF 等二进制格式暂不支持，返回空文本并提示转换
            text = ""
            warnings.append("暂不支持 PDF 二进制解析，请转为 txt/md 后上传")
        else:
            text = self._decode_text(data)
        # 解析结果为空时补充告警，方便调用方判断是否跳过
        if not text.strip():
            warnings.append("解析结果为空")
        return {
            "text": text,
            "title": title,
            "metadata": {"content_type": suffix.lstrip(".") or "text"},
            "warnings": warnings,
        }

    # ------------------------------------------------------------------ 内部
    # 依次尝试常见编码解码字节（兜底忽略非法字符）
    @staticmethod
    def _decode_text(data: bytes) -> str:
        for encoding in ("utf-8", "utf-8-sig", "gbk"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="ignore")

    # 解析 JSON 并把嵌套结构展平为逐行“键路径: 值”
    def _parse_json(self, data: bytes, warnings: list[str]) -> str:
        raw = self._decode_text(data).strip()
        if not raw:
            return ""
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            # JSON 非法时记录告警并退回原始文本
            warnings.append(f"JSON 解析失败: {exc}")
            return raw
        lines: list[str] = []

        # 递归遍历 JSON 节点，把键路径与叶子值拼接成可检索文本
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

    # 解析 CSV/TSV，把每行记录转成“列名: 单元格”拼接
    def _parse_csv(self, data: bytes, suffix: str) -> str:
        raw = self._decode_text(data)
        delimiter = "\t" if suffix == ".tsv" else ","
        try:
            reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
            # 过滤掉整行为空的记录
            rows = [row for row in reader if any(cell.strip() for cell in row)]
        except csv.Error:
            # CSV 格式异常时退回原始文本
            return raw
        if not rows:
            return ""
        header = rows[0]
        lines: list[str] = []
        # 把首行当作表头，后续每行生成“列名: 值”形式的描述
        for row in rows[1:]:
            pairs = [
                f"{header[index] if index < len(header) else f'列{index}'}: {cell}"
                for index, cell in enumerate(row)
            ]
            lines.append("；".join(pairs))
        return "\n".join(lines) or "；".join(header)

    # 解析 DOCX：读取压缩包内的 word/document.xml 并提取段落
    def _parse_docx(self, data: bytes, warnings: list[str]) -> str:
        """通过 zipfile 读取 word/document.xml，提取段落文本。"""
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                xml_bytes = archive.read("word/document.xml")
        except (KeyError, zipfile.BadZipFile) as exc:
            # 非合法 docx 或缺少主文档 XML 时记录告警
            warnings.append(f"DOCX 解析失败: {exc}")
            return ""
        try:
            root = ElementTree.fromstring(xml_bytes)
        except ElementTree.ParseError as exc:
            warnings.append(f"DOCX XML 解析失败: {exc}")
            return ""
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs: list[str] = []
        # 遍历所有段落节点，把段内文本节点拼接成一段
        for paragraph in root.iter(f"{namespace}p"):
            texts = [
                node.text or ""
                for node in paragraph.iter(f"{namespace}t")
                if node.text
            ]
            if texts:
                paragraphs.append("".join(texts))
        return "\n".join(paragraphs)


# 全局单例：其它模块直接复用同一个解析器
document_parser = DocumentParser()
