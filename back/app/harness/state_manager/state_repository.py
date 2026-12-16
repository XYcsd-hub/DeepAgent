"""检查点持久化：默认写入 data/state/checkpoints.json，失败时仅保留内存。

仓库在进程内维护一份检查点字典，并根据需要同步到本地 JSON 文件：
1. 懒加载：首次访问时从 JSON 文件读取历史检查点（读取失败仅告警）。
2. 写入持久化：保存/裁剪时先写临时文件再原子替换，避免文件写坏。
3. 查询与裁剪：支持按检查点 ID 获取、按 Agent ID 过滤列表，并按时间裁剪旧记录。
4. 降级策略：磁盘读写失败时只保留内存数据，不影响主流程。

核心流程：
1. 懒加载检查点（StateRepository._ensure_loaded）
首次访问从磁盘恢复数据
检查加载标记后读取 data/state/checkpoints.json 并填入内存字典，读取异常仅记录告警并继续使用内存。

2. 持久化写入（StateRepository._flush）
将内存数据落盘
确保目录存在后先写入 .tmp 临时文件，再原子替换目标 JSON 文件，写入失败仅记录告警。

3. 保存与查询（save / get / list）
维护检查点读写
save() 在锁内加载后写入内存并持久化；get() 按 ID 查询；list() 按创建时间倒序返回，可按 Agent ID 过滤。

4. 裁剪记录（StateRepository.prune）
删除超出容量的旧记录
记录数超过 max_records 时按创建时间升序删除最旧的多余记录，并重新持久化。
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR

logger = logging.getLogger(__name__)


# 检查点仓库：内存字典 + 本地 JSON 文件持久化
class StateRepository:
    # 初始化仓库（默认文件为后端目录下的 data/state/checkpoints.json）
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or BACKEND_DIR / "data" / "state" / "checkpoints.json"
        self._lock = threading.RLock()
        self._memory: dict[str, dict[str, Any]] = {}
        self._loaded = False

    # 首次访问时从磁盘加载检查点（失败只告警并继续使用内存）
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

    # 将内存数据写入 JSON 文件（先写临时文件再替换，失败仅告警）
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

    # 保存一个检查点并持久化
    def save(self, checkpoint: dict[str, Any]) -> None:
        with self._lock:
            self._ensure_loaded()
            self._memory[checkpoint["checkpoint_id"]] = checkpoint
            self._flush()

    # 按检查点 ID 获取检查点
    def get(self, checkpoint_id: str) -> dict[str, Any] | None:
        with self._lock:
            self._ensure_loaded()
            return self._memory.get(checkpoint_id)

    # 列出检查点（按创建时间倒序），可选按 Agent ID 过滤
    def list(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            self._ensure_loaded()
            records = list(self._memory.values())
        if agent_id:
            records = [item for item in records if item.get("agent_id") == agent_id]
        records.sort(key=lambda item: item.get("created_at", ""), reverse=True)
        return records

    # 裁剪检查点，仅保留最新的最大记录数
    def prune(self, max_records: int = 200) -> None:
        with self._lock:
            self._ensure_loaded()
            if len(self._memory) <= max_records:
                return
            # 按创建时间升序排列，删除最旧的超出部分
            ordered = sorted(
                self._memory.values(), key=lambda item: item.get("created_at", "")
            )
            for item in ordered[: len(self._memory) - max_records]:
                self._memory.pop(item["checkpoint_id"], None)
            self._flush()
