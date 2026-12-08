"""执行日志查询（读取 logs/app.log 尾部）。"""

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


class LogMonitor:
    def log_file(self) -> Path:
        path = Path(settings.log_dir)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        return path / "app.log"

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

    def query(self, limit: int = 200, level: str | None = None) -> list[dict[str, Any]]:
        level = level.upper() if level else None
        records: list[dict[str, Any]] = []
        for raw in self.tail(limit * 3):
            match = _LINE_NEW_RE.match(raw)
            request_id = ""
            if match:
                request_id = (match.group("request_id") or "").strip()
            else:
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


log_monitor = LogMonitor()
