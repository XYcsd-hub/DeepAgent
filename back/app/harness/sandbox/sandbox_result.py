"""沙箱执行结果：统一数据结构与输出截断。

定义一次沙箱执行的结果结构及输出处理工具：
1. truncate_output：把字节/文本输出转为 UTF-8 文本并按字节上限截断。
2. SandboxResult：保存执行状态、stdout/stderr、退出码、耗时与错误码。
3. to_dict / infrastructure_error：结果序列化与基建错误结果构造。

核心流程：
1. 输出截断（truncate_output）
转换并限制输出长度
将 bytes/str 转为 UTF-8 文本，按字节上限截断并忽略不完整多字节字符，返回文本与是否截断标志。

2. 结果结构定义（SandboxResult）
记录执行结果
数据类包含 success、stdout、stderr、exit_code、timed_out、duration_ms、truncated、error、image 与 error_code。

3. 结果序列化（SandboxResult.to_dict）
输出工具 data 字段
把各结果字段转为字典，duration_ms 保留两位小数。

4. 基建错误构造（infrastructure_error）
生成失败结果
以 success=False、错误消息与错误码构造 SandboxResult，可选携带耗时与镜像名。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


# 把输出转为文本并按 UTF-8 字节数截断，返回 (文本, 是否截断)
def truncate_output(raw: bytes | str | None, limit: int) -> tuple[str, bool]:
    """把输出转为文本并按 UTF-8 字节数截断，返回 ``(文本, 是否截断)``。"""
    if raw is None:
        return "", False
    # 字节内容按 UTF-8 解码，非法字节用替换符兜底
    if isinstance(raw, (bytes, bytearray)):
        text = bytes(raw).decode("utf-8", errors="replace")
    else:
        text = str(raw)
    # 上限非正数时直接返回空文本
    if limit <= 0:
        return "", bool(text)
    encoded = text.encode("utf-8")
    if len(encoded) <= limit:
        return text, False
    # 按字节截断后再解码，忽略被截断的不完整多字节字符
    return encoded[:limit].decode("utf-8", errors="ignore"), True


# 一次沙箱执行的结果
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

    # 序列化为工具 data 字段（耗时保留两位小数）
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

    # 构造沙箱基建错误结果（data 为空、带错误码）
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
