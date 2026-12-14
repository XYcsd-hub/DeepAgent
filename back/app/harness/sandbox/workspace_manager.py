"""会话工作区：路径禁锢、配额、TTL 清理与文件操作。

工作区位于宿主机 ``{workspace_dir}/{session_id}/``，执行时以读写方式挂载到
容器 ``/workspace``。所有路径在进入文件系统前都会做归一化与越界校验。
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.harness.sandbox.sandbox_config import SandboxConfig
from app.harness.sandbox.sandbox_result import truncate_output

logger = logging.getLogger(__name__)

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_MAX_LIST_ITEMS = 1000


class WorkspaceError(ValueError):
    """工作区操作错误（带错误码）。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(str(message))
        self.code = str(code)
        self.message = str(message)


class WorkspaceManager:
    """会话工作区管理器（线程安全）。"""

    def __init__(
        self,
        config: SandboxConfig | None = None,
        root: Path | str | None = None,
    ) -> None:
        self._config = config or SandboxConfig.from_settings()
        self._root = Path(root) if root is not None else self._config.workspace_root
        self._root = self._root.resolve()
        self._lock = threading.RLock()

    @property
    def root(self) -> Path:
        return self._root

    @property
    def config(self) -> SandboxConfig:
        return self._config

    # ------------------------------------------------------------------ 路径
    @staticmethod
    def validate_session_id(session_id: str) -> str:
        sid = str(session_id or "")
        if not SESSION_ID_RE.match(sid):
            raise WorkspaceError(
                "INVALID_SESSION_ID", f"非法 session_id: {sid!r}"
            )
        return sid

    def ensure(self, session_id: str) -> Path:
        """创建工作区及 input/output 目录，并刷新活跃时间。"""
        with self._lock:
            base = self._base(session_id)
            base.mkdir(parents=True, exist_ok=True)
            (base / "input").mkdir(exist_ok=True)
            (base / "output").mkdir(exist_ok=True)
            self._touch(base)
            return base

    def resolve(
        self, session_id: str, path: str | None, *, must_exist: bool = False
    ) -> Path:
        """把工作区相对路径解析为绝对路径；越界时抛 ``WorkspaceError``。"""
        base = self._base(session_id)
        target = self._normalize(base, path)
        if must_exist and not target.exists():
            raise WorkspaceError("FILE_NOT_FOUND", f"文件不存在: {path}")
        return target

    def _base(self, session_id: str) -> Path:
        sid = self.validate_session_id(session_id)
        base = (self._root / sid).resolve()
        if base != self._root and self._root not in base.parents:
            raise WorkspaceError("INVALID_SESSION_ID", f"非法 session_id: {sid!r}")
        return base

    def _normalize(self, base: Path, path: str | None) -> Path:
        rel = str(path or "").strip().replace("\\", "/")
        if rel in {"", ".", "./"}:
            return base
        if rel.startswith("/") or _DRIVE_RE.match(rel):
            raise WorkspaceError("INVALID_PATH", f"不允许绝对路径: {path}")
        candidate = (base / rel).resolve()
        if candidate != base and base not in candidate.parents:
            raise WorkspaceError("INVALID_PATH", f"路径越界: {path}")
        return candidate

    @staticmethod
    def _relative(base: Path, target: Path) -> str:
        if target == base:
            return "."
        try:
            return target.relative_to(base).as_posix()
        except ValueError:  # pragma: no cover - 已由 _normalize 保证
            return target.name

    # ------------------------------------------------------------------ 写
    def write_text(
        self, session_id: str, path: str, content: str
    ) -> dict[str, Any]:
        return self.write_bytes(session_id, path, str(content).encode("utf-8"))

    def write_bytes(
        self, session_id: str, path: str, data: bytes
    ) -> dict[str, Any]:
        base = self._base(session_id)
        target = self._normalize(base, path)
        if target == base:
            raise WorkspaceError("INVALID_PATH", "不允许写入工作区根目录")
        size = len(data)
        if size > self._config.workspace_max_file_bytes:
            raise WorkspaceError(
                "WORKSPACE_FILE_TOO_LARGE",
                f"文件超过大小上限（{self._config.workspace_max_file_bytes} 字节）",
            )
        with self._lock:
            self._check_quota(base, target, size)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            self._touch(base)
        return {
            "session_id": session_id,
            "path": self._relative(base, target),
            "size": size,
        }

    def _check_quota(self, base: Path, target: Path, new_size: int) -> None:
        total, count = self._usage(base)
        existing = target.stat().st_size if target.is_file() else 0
        is_new_file = not target.is_file()
        if is_new_file and count >= self._config.workspace_max_files:
            raise WorkspaceError(
                "WORKSPACE_QUOTA_EXCEEDED",
                f"文件数超过上限（{self._config.workspace_max_files}）",
            )
        if total - existing + new_size > self._config.workspace_max_bytes:
            raise WorkspaceError(
                "WORKSPACE_QUOTA_EXCEEDED",
                f"工作区容量超过上限（{self._config.workspace_max_bytes} 字节）",
            )

    # ------------------------------------------------------------------ 读
    def read_text(self, session_id: str, path: str) -> dict[str, Any]:
        base = self._base(session_id)
        target = self._normalize(base, path)
        if not target.is_file():
            raise WorkspaceError("FILE_NOT_FOUND", f"文件不存在: {path}")
        raw = target.read_bytes()
        binary = b"\x00" in raw[:4096]
        if binary:
            content, truncated = None, False
        else:
            content, truncated = truncate_output(
                raw, self._config.max_output_bytes
            )
        self._touch(base)
        return {
            "session_id": session_id,
            "path": self._relative(base, target),
            "size": len(raw),
            "binary": binary,
            "content": content,
            "truncated": truncated,
        }

    def list_files(
        self, session_id: str, path: str = ".", *, recursive: bool = False
    ) -> dict[str, Any]:
        base = self._base(session_id)
        target = self._normalize(base, path)
        if not target.exists():
            raise WorkspaceError("FILE_NOT_FOUND", f"目录不存在: {path}")
        if not target.is_dir():
            raise WorkspaceError("INVALID_PATH", f"不是目录: {path}")
        iterator = target.rglob("*") if recursive else target.iterdir()
        items: list[dict[str, Any]] = []
        for entry in sorted(iterator, key=lambda item: item.as_posix()):
            try:
                stat = entry.stat()
            except OSError:  # pragma: no cover - 并发删除
                continue
            items.append(
                {
                    "path": self._relative(base, entry),
                    "name": entry.name,
                    "is_dir": entry.is_dir(),
                    "size": 0 if entry.is_dir() else int(stat.st_size),
                    "modified_at": datetime.fromtimestamp(
                        stat.st_mtime, timezone.utc
                    ).isoformat(),
                }
            )
            if len(items) >= _MAX_LIST_ITEMS:
                break
        self._touch(base)
        return {
            "session_id": session_id,
            "path": self._relative(base, target),
            "items": items,
            "count": len(items),
        }

    # ------------------------------------------------------------------ 删除
    def delete(self, session_id: str, path: str) -> dict[str, Any]:
        base = self._base(session_id)
        target = self._normalize(base, path)
        if target == base:
            raise WorkspaceError("INVALID_PATH", "不能通过该接口删除工作区根目录")
        if not target.exists():
            raise WorkspaceError("FILE_NOT_FOUND", f"文件不存在: {path}")
        with self._lock:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
            self._touch(base)
        return {
            "session_id": session_id,
            "path": self._relative(base, target),
            "deleted": True,
        }

    def delete_workspace(self, session_id: str) -> dict[str, Any]:
        base = self._base(session_id)
        with self._lock:
            existed = base.exists()
            if existed:
                shutil.rmtree(base)
        return {"session_id": session_id, "deleted": existed}

    # ------------------------------------------------------------------ 信息
    def info(self, session_id: str) -> dict[str, Any]:
        base = self._base(session_id)
        exists = base.is_dir()
        total, count = self._usage(base) if exists else (0, 0)
        last_used = (
            datetime.fromtimestamp(base.stat().st_mtime, timezone.utc).isoformat()
            if exists
            else None
        )
        return {
            "session_id": session_id,
            "exists": exists,
            "path": str(base),
            "file_count": count,
            "total_bytes": total,
            "max_bytes": self._config.workspace_max_bytes,
            "max_files": self._config.workspace_max_files,
            "last_used_at": last_used,
        }

    def list_workspaces(self) -> list[dict[str, Any]]:
        if not self._root.is_dir():
            return []
        result = []
        for entry in sorted(self._root.iterdir()):
            if entry.is_dir() and SESSION_ID_RE.match(entry.name):
                result.append(self.info(entry.name))
        return result

    def cleanup_expired(self, *, now: float | None = None) -> list[str]:
        """删除超过 TTL 未访问的工作区，返回被删除的 session_id。"""
        if not self._root.is_dir():
            return []
        deadline = (now if now is not None else time.time()) - float(
            self._config.workspace_ttl_seconds
        )
        removed: list[str] = []
        with self._lock:
            for entry in self._root.iterdir():
                if not entry.is_dir() or not SESSION_ID_RE.match(entry.name):
                    continue
                try:
                    mtime = entry.stat().st_mtime
                except OSError:  # pragma: no cover
                    continue
                if mtime < deadline:
                    shutil.rmtree(entry, ignore_errors=True)
                    removed.append(entry.name)
        if removed:
            logger.info("清理过期沙箱工作区: %s", ", ".join(removed))
        return removed

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _usage(base: Path) -> tuple[int, int]:
        total = 0
        count = 0
        for root, _dirs, files in os.walk(base):
            for name in files:
                try:
                    total += (Path(root) / name).stat().st_size
                    count += 1
                except OSError:  # pragma: no cover - 并发删除
                    continue
        return total, count

    @staticmethod
    def _touch(path: Path) -> None:
        try:
            os.utime(path, None)
        except OSError:  # pragma: no cover
            pass


# 全局单例：工具层与 API 层共享同一工作区根目录与配额
workspace_manager = WorkspaceManager()

__all__ = ["WorkspaceManager", "WorkspaceError", "workspace_manager"]
