"""执行日志查询模块（读取 logs/app.log 尾部）。

用于管理端查看最近运行日志：
1. 定位日志文件：基于 ``settings.log_dir`` 计算 ``app.log`` 路径。
2. 尾部读取：按行读取最后 N 行原始文本。
3. 结构化解析：同时兼容带 request_id 的新格式与旧格式，并按日志级别过滤。

核心流程：
1. 日志路径定位（LogMonitor.log_file）
确定日志文件位置
读取 settings.log_dir，相对路径基于 BACKEND_DIR 拼接，返回其下的 app.log 路径。

2. 尾部读取（LogMonitor.tail）
读取原始日志行
文件不存在或读取失败时返回空列表，否则读取全部行并截取最后 limit 行（至少 1 行）返回。

3. 格式解析与过滤（LogMonitor.query）
结构化日志记录
多读 limit*3 行原始文本，优先用 _LINE_NEW_RE 匹配新格式（含 request_id），失败则用 _LINE_OLD_RE 匹配旧格式，按 level 过滤后返回最后 limit 条结构化记录。

4. 单例导出（log_monitor）
提供全局实例
模块底部创建 LogMonitor 全局单例 log_monitor 供管理接口查询日志。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR, settings

# 新格式：时间|级别|request_id|logger|消息；旧格式：时间|级别|logger|消息
_LINE_NEW_RE = re.compile(
    r"^(?P<timestamp>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s*\|\s*"
    r"(?P<level>[A-Z]+)\s*\|\s*(?P<request_id>[^|]*?)\s*\|\s*"
    r"(?P<logger>[^|]+?)\s*\|\s*(?P<message>.*)$"
)
_LINE_OLD_RE = re.compile(
    r"^(?P<timestamp>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s*\|\s*"
    r"(?P<level>[A-Z]+)\s*\|\s*(?P<logger>[^|]+?)\s*\|\s*(?P<message>.*)$"
)


# 日志监控器
class LogMonitor:
    # ---- 计算日志文件路径
    def log_file(self) -> Path:
        path = Path(settings.log_dir)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        return path / "app.log"

    # ---- 读取日志尾部原始行
    def tail(self, limit: int = 200) -> list[str]:
        path = self.log_file()
        if not path.exists():
            return []
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                lines = handle.readlines()
            return [line.rstrip("\n") for line in lines[-max(limit, 1) :]]
        except OSError:
            return []

    # ---- 查询并结构化解析日志（可按级别过滤）
    def query(self, limit: int = 200, level: str | None = None) -> list[dict[str, Any]]:
        level = level.upper() if level else None
        records: list[dict[str, Any]] = []
        # 多读一些原始行，过滤后再截取最后 limit 条
        for raw in self.tail(limit * 3):
            match = _LINE_NEW_RE.match(raw)
            request_id = ""
            if match:
                request_id = (match.group("request_id") or "").strip()
            else:
                # 新格式匹配失败则尝试旧格式
                match = _LINE_OLD_RE.match(raw)
            if not match:
                continue
            if level and match.group("level") != level:
                continue
            records.append(
                {
                    "timestamp": match.group("timestamp"),
                    "level": match.group("level"),
                    "request_id": request_id,
                    "logger": match.group("logger").strip(),
                    "message": match.group("message"),
                    "raw": raw,
                }
            )
        return records[-limit:]


# 全局单例
log_monitor = LogMonitor()
