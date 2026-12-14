"""沙箱执行结果：统一数据结构与输出截断。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def truncate_output(raw: bytes | str | None, limit: int) -> tuple[str, bool]:
    """把输出转为文本并按 UTF-8 字节数截断，返回 ``(文本, 是否截断)``。"""
    if raw is None:
        return "", False
    if isinstance(raw, (bytes, bytearray)):
        text = bytes(raw).decode("utf-8", errors="replace")
    else:
        text = str(raw)
    if limit <= 0:
        return "", bool(text)
    encoded = text.encode("utf-8")
    if len(encoded) <= limit:
        return text, False
    return encoded[:limit].decode("utf-8", errors="ignore"), True


@dataclass
class SandboxResult:
    """一次沙箱执行的结果。

    ``success`` 表示执行是否正常完成（进程退出码为 0 且未超时）；
    程序非零退出与沙箱基建故障都会得到 ``success=False``，
    前者保留完整 stdout/stderr，后者带 ``error_code``。
    """

    success: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    timed_out: bool = False
    duration_ms: float = 0.0
    truncated: bool = False
    error: str | None = None
    image: str = ""
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """序列化为工具 ``data`` 字段。"""
        return {
            "success": self.success,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "exit_code": self.exit_code,
            "timed_out": self.timed_out,
            "duration_ms": round(float(self.duration_ms or 0), 2),
            "truncated": self.truncated,
            "error": self.error,
            "error_code": self.error_code,
            "image": self.image,
        }

    @classmethod
    def infrastructure_error(
        cls,
        code: str,
        message: str,
        *,
        duration_ms: float = 0.0,
        image: str = "",
    ) -> "SandboxResult":
        """构造沙箱基建错误结果（data 为空、带错误码）。"""
        return cls(
            success=False,
            error=str(message),
            error_code=str(code),
            duration_ms=duration_ms,
            image=image,
        )


__all__ = ["SandboxResult", "truncate_output"]
