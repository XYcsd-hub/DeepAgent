"""检查点持久化：默认写入 data/state/checkpoints.json，失败时仅保留内存。"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR

logger = logging.getLogger(__name__)


class StateRepository:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or BACKEND_DIR / "data" / "state" / "checkpoints.json"
        self._lock = threading.RLock()
        self._memory: dict[str, dict[str, Any]] = {}
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            if self._path.exists():
                payload = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    self._memory = payload
        except Exception as exc:  # pragma: no cover
            logger.warning("读取状态检查点失败: %s", exc)

    def _flush(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(self._memory, ensure_ascii=False, default=str),
                encoding="utf-8",
            )
            tmp.replace(self._path)
        except OSError as exc:  # pragma: no cover
            logger.warning("写入状态检查点失败（仅保留内存）: %s", exc)

    def save(self, checkpoint: dict[str, Any]) -> None:
        with self._lock:
            self._ensure_loaded()
            self._memory[checkpoint["checkpoint_id"]] = checkpoint
            self._flush()

    def get(self, checkpoint_id: str) -> dict[str, Any] | None:
        with self._lock:
            self._ensure_loaded()
            return self._memory.get(checkpoint_id)

    def list(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            self._ensure_loaded()
            records = list(self._memory.values())
        if agent_id:
            records = [item for item in records if item.get("agent_id") == agent_id]
        records.sort(key=lambda item: item.get("created_at", ""), reverse=True)
        return records

    def prune(self, max_records: int = 200) -> None:
        with self._lock:
            self._ensure_loaded()
            if len(self._memory) <= max_records:
                return
            ordered = sorted(
                self._memory.values(), key=lambda item: item.get("created_at", "")
            )
            for item in ordered[: len(self._memory) - max_records]:
                self._memory.pop(item["checkpoint_id"], None)
            self._flush()
