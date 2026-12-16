"""会话工作区：路径禁锢、配额、TTL 清理与文件操作。

工作区位于宿主机 ``{workspace_dir}/{session_id}/``，执行时以读写方式挂载到
容器 ``/workspace``。所有路径在进入文件系统前都会做归一化与越界校验。

核心功能：
1. 路径校验：校验 session_id 规则并把相对路径解析为工作区内的绝对路径，防止越界。
2. 文件读写：write_text / write_bytes / read_text / list_files 提供受限的文件操作。
3. 配额控制：写入前检查单文件大小、文件总数与工作区总容量上限。
4. 删除与清理：支持删除文件/目录、删除整个工作区，以及按 TTL 清理过期工作区。
5. 用量统计：统计目录总字节数、文件数并刷新工作区最近活跃时间。

核心流程：
1. 路径校验与归一化（validate_session_id / _base / _normalize / resolve）
限定工作区路径范围
校验 session_id 命名规则，把相对路径解析到会话工作区目录内，拒绝绝对路径与 ../ 越界，resolve 可选校验文件存在。

2. 工作区创建（WorkspaceManager.ensure）
准备会话目录
创建会话工作区及 input、output 子目录，并调用 _touch 刷新活跃时间。

3. 文件写入与配额检查（write_text / write_bytes / _check_quota）
受限写入文件
按 UTF-8 转字节复用 write_bytes，校验非根目录、单文件大小、文件总数与工作区总容量后写入并刷新活跃时间。

4. 文件读取与列举（read_text / list_files）
读取工作区内容
read_text 检测二进制内容并按 max_output_bytes 截断文本；list_files 支持递归列举并按路径排序，最多返回规定条目数。

5. 删除与过期清理（delete / delete_workspace / cleanup_expired）
删除工作区数据
删除指定文件/目录或整个会话工作区，cleanup_expired 根据目录 mtime 与 TTL 删除过期工作区并返回 session_id 列表。

6. 用量统计与信息查询（_usage / info / list_workspaces）
输出工作区元信息
遍历目录统计总字节数与文件数，info 返回存在性、配额与最近使用时间，list_workspaces 枚举所有合法会话工作区。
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

# session_id 合法格式：仅允许字母、数字、下划线与短横线，长度 1-64
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# Windows 盘符前缀匹配（用于拦截绝对路径）
_DRIVE_RE = re.compile(r"^[A-Za-z]:")
# 单次目录列举的最大条目数，避免返回过大结果
_MAX_LIST_ITEMS = 1000


# 工作区操作错误（带错误码）
class WorkspaceError(ValueError):
    """工作区操作错误（带错误码）。"""

    # 初始化错误，保存错误码与消息
    def __init__(self, code: str, message: str) -> None:
        super().__init__(str(message))
        self.code = str(code)
        self.message = str(message)


# 会话工作区管理器（线程安全）
class WorkspaceManager:
    """会话工作区管理器（线程安全）。"""

    # 初始化管理器（确定根目录并解析为绝对路径）
    def __init__(
        self,
        config: SandboxConfig | None = None,
        root: Path | str | None = None,
    ) -> None:
        self._config = config or SandboxConfig.from_settings()
        self._root = Path(root) if root is not None else self._config.workspace_root
        self._root = self._root.resolve()
        self._lock = threading.RLock()

    # 工作区根目录
    @property
    def root(self) -> Path:
        return self._root

    # 沙箱配置
    @property
    def config(self) -> SandboxConfig:
        return self._config

    # ------------------------------------------------------------------ 路径
    # 校验 session_id 是否符合允许的字符与长度规则
    @staticmethod
    def validate_session_id(session_id: str) -> str:
        sid = str(session_id or "")
        if not SESSION_ID_RE.match(sid):
            raise WorkspaceError(
                "INVALID_SESSION_ID", f"非法 session_id: {sid!r}"
            )
        return sid

    # 创建工作区及 input/output 目录，并刷新活跃时间
    def ensure(self, session_id: str) -> Path:
        """创建工作区及 input/output 目录，并刷新活跃时间。"""
        with self._lock:
            base = self._base(session_id)
            base.mkdir(parents=True, exist_ok=True)
            (base / "input").mkdir(exist_ok=True)
            (base / "output").mkdir(exist_ok=True)
            self._touch(base)
            return base

    # 把工作区相对路径解析为绝对路径；越界或文件缺失时抛 WorkspaceError
    def resolve(
        self, session_id: str, path: str | None, *, must_exist: bool = False
    ) -> Path:
        """把工作区相对路径解析为绝对路径；越界时抛 ``WorkspaceError``。"""
        base = self._base(session_id)
        target = self._normalize(base, path)
        if must_exist and not target.exists():
            raise WorkspaceError("FILE_NOT_FOUND", f"文件不存在: {path}")
        return target

    # 获取并校验某个会话的工作区根目录
    def _base(self, session_id: str) -> Path:
        sid = self.validate_session_id(session_id)
        base = (self._root / sid).resolve()
        # 二次校验解析后的目录必须位于工作区根目录内
        if base != self._root and self._root not in base.parents:
            raise WorkspaceError("INVALID_SESSION_ID", f"非法 session_id: {sid!r}")
        return base

    # 把相对路径归一化到工作区内，拦截绝对路径与 ../ 越界
    def _normalize(self, base: Path, path: str | None) -> Path:
        rel = str(path or "").strip().replace("\\", "/")
        if rel in {"", ".", "./"}:
            return base
        # 拒绝绝对路径（POSIX 斜杠开头或 Windows 盘符开头）
        if rel.startswith("/") or _DRIVE_RE.match(rel):
            raise WorkspaceError("INVALID_PATH", f"不允许绝对路径: {path}")
        candidate = (base / rel).resolve()
        # 解析后必须仍是工作区根目录或其子路径，防止路径穿越
        if candidate != base and base not in candidate.parents:
            raise WorkspaceError("INVALID_PATH", f"路径越界: {path}")
        return candidate

    # 计算目标相对工作区根目录的 POSIX 路径
    @staticmethod
    def _relative(base: Path, target: Path) -> str:
        if target == base:
            return "."
        try:
            return target.relative_to(base).as_posix()
        except ValueError:  # pragma: no cover - 已由 _normalize 保证
            return target.name

    # ------------------------------------------------------------------ 写
    # 写入文本文件（按 UTF-8 编码后复用 write_bytes）
    def write_text(
        self, session_id: str, path: str, content: str
    ) -> dict[str, Any]:
        return self.write_bytes(session_id, path, str(content).encode("utf-8"))

    # 写入字节文件：校验路径、单文件大小与工作区配额
    def write_bytes(
        self, session_id: str, path: str, data: bytes
    ) -> dict[str, Any]:
        base = self._base(session_id)
        target = self._normalize(base, path)
        if target == base:
            raise WorkspaceError("INVALID_PATH", "不允许写入工作区根目录")
        size = len(data)
        # 单文件大小上限校验
        if size > self._config.workspace_max_file_bytes:
            raise WorkspaceError(
                "WORKSPACE_FILE_TOO_LARGE",
                f"文件超过大小上限（{self._config.workspace_max_file_bytes} 字节）",
            )
        with self._lock:
            # 写入前检查文件数与总容量配额，成功后创建父目录并刷新活跃时间
            self._check_quota(base, target, size)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            self._touch(base)
        return {
            "session_id": session_id,
            "path": self._relative(base, target),
            "size": size,
        }

    # 检查文件数与工作区总容量配额（覆盖已有文件时扣除其原大小）
    def _check_quota(self, base: Path, target: Path, new_size: int) -> None:
        total, count = self._usage(base)
        existing = target.stat().st_size if target.is_file() else 0
        is_new_file = not target.is_file()
        # 新增文件时检查文件总数上限
        if is_new_file and count >= self._config.workspace_max_files:
            raise WorkspaceError(
                "WORKSPACE_QUOTA_EXCEEDED",
                f"文件数超过上限（{self._config.workspace_max_files}）",
            )
        # 检查写入后的总容量是否超过上限
        if total - existing + new_size > self._config.workspace_max_bytes:
            raise WorkspaceError(
                "WORKSPACE_QUOTA_EXCEEDED",
                f"工作区容量超过上限（{self._config.workspace_max_bytes} 字节）",
            )

    # ------------------------------------------------------------------ 读
    # 读取文本文件，自动识别二进制内容并按最大输出字节数截断
    def read_text(self, session_id: str, path: str) -> dict[str, Any]:
        base = self._base(session_id)
        target = self._normalize(base, path)
        if not target.is_file():
            raise WorkspaceError("FILE_NOT_FOUND", f"文件不存在: {path}")
        raw = target.read_bytes()
        # 前 4096 字节含空字节视为二进制文件，不返回文本内容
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

    # 列出目录内容（支持递归），结果按路径排序并限制最大条目数
    def list_files(
        self, session_id: str, path: str = ".", *, recursive: bool = False
    ) -> dict[str, Any]:
        base = self._base(session_id)
        target = self._normalize(base, path)
        if not target.exists():
            raise WorkspaceError("FILE_NOT_FOUND", f"目录不存在: {path}")
        if not target.is_dir():
            raise WorkspaceError("INVALID_PATH", f"不是目录: {path}")
        # 递归时使用 rglob，否则仅列出直接子项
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
            # 达到条目上限后停止遍历，避免响应过大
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
    # 删除工作区内的文件或目录（不允许删除工作区根目录）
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

    # 删除整个会话工作区
    def delete_workspace(self, session_id: str) -> dict[str, Any]:
        base = self._base(session_id)
        with self._lock:
            existed = base.exists()
            if existed:
                shutil.rmtree(base)
        return {"session_id": session_id, "deleted": existed}

    # ------------------------------------------------------------------ 信息
    # 返回工作区基础信息（是否存在、文件数、总容量、最近使用时间与配额）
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

    # 列出根目录下所有符合命名规则的会话工作区信息
    def list_workspaces(self) -> list[dict[str, Any]]:
        if not self._root.is_dir():
            return []
        result = []
        for entry in sorted(self._root.iterdir()):
            # 仅统计目录且名称符合 session_id 规则的条目
            if entry.is_dir() and SESSION_ID_RE.match(entry.name):
                result.append(self.info(entry.name))
        return result

    # 删除超过 TTL 未访问的工作区，返回被删除的 session_id
    def cleanup_expired(self, *, now: float | None = None) -> list[str]:
        """删除超过 TTL 未访问的工作区，返回被删除的 session_id。"""
        if not self._root.is_dir():
            return []
        # 计算截止时间戳：当前时间减去 TTL 秒数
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
                # 目录修改时间早于截止时间则视为过期并删除
                if mtime < deadline:
                    shutil.rmtree(entry, ignore_errors=True)
                    removed.append(entry.name)
        if removed:
            logger.info("清理过期沙箱工作区: %s", ", ".join(removed))
        return removed

    # ------------------------------------------------------------------ 内部
    # 统计目录内的总字节数与文件数（忽略并发删除导致的错误）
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

    # 刷新目录/文件的访问与修改时间（用于 TTL 判断）
    @staticmethod
    def _touch(path: Path) -> None:
        try:
            os.utime(path, None)
        except OSError:  # pragma: no cover
            pass


# 全局单例：工具层与 API 层共享同一工作区根目录与配额
workspace_manager = WorkspaceManager()

__all__ = ["WorkspaceManager", "WorkspaceError", "workspace_manager"]
