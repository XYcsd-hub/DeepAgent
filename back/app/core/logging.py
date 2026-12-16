"""
统一日志配置：请求 ID、敏感信息脱敏、控制台与滚动文件输出。
实现了四个核心功能：
1. 统一日志格式：记录时间、日志等级、请求 ID、模块名称和日志内容。
2. 请求 ID 追踪：给每条日志关联请求 ID，方便排查问题。
3. 敏感信息脱敏：自动隐藏密码、Token、API Key 等信息。
4. 日志输出管理：同时输出到控制台和日志文件，并支持日志文件自动轮转。

核心流程：
1. 日志上下文定义（request_id_var）
传递请求 ID
使用 ContextVar 保存当前请求 ID 默认 "-"，供日志过滤器在记录每条日志时读取。

2. 敏感信息脱敏（redact_text）
隐藏密码与令牌
依次匹配并替换 Bearer 令牌、JWT、带引号的键值对、普通键值对以及连接串中的密码，输出脱敏后的文本。

3. 日志过滤与格式化（RequestIdFilter / RedactingFormatter）
补充请求 ID 并统一脱敏
RequestIdFilter 把 request_id_var 写入 LogRecord；RedactingFormatter 在格式化完成后调用 redact_text。

4. 日志系统初始化（setup_logging）
配置控制台与滚动文件
按 settings.log_level 设置根日志级别，添加带过滤器和脱敏格式器的控制台处理器与 RotatingFileHandler（10MB、5 个备份），目录不可写时降级为仅控制台，并降低 uvicorn/httpx 日志级别。

5. 获取日志器（get_logger）
按模块名取记录器
get_logger 返回 logging.getLogger(name)，供各模块统一获取日志记录器。
"""

from __future__ import annotations

import logging
import re
import sys
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.core.config import BACKEND_DIR, settings

_LOG_FORMAT = (
    "%(asctime)s | %(levelname)-7s | %(request_id)s | %(name)s | %(message)s"
)
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_configured = False

# 请求级上下文，供日志过滤器读取
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_SENSITIVE_KEYS = (
    r"password|passwd|pwd|password_hash|token|access_token|refresh_token|"
    r"authorization|secret|secret_key|api_key|llm_key|redis_password|"
    r"postgres_password|client_secret"
)
# JSON / dict 风格："password": "xxx"
_QUOTED_KEY_VALUE_PATTERN = re.compile(
    rf"(?i)(['\"])({_SENSITIVE_KEYS})\1\s*:\s*(['\"])([^'\"]*)\3"
)
# 键值型敏感字段（password=xxx / token: xxx）
_KEY_VALUE_PATTERN = re.compile(
    rf"(?i)\b({_SENSITIVE_KEYS})\b\s*[=:]\s*(['\"]?)([^'\"\s,;]+)\2"
)
# Bearer / JWT
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+")
_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")
# 连接串中的密码：scheme://user:password@host
_URL_PASSWORD_PATTERN = re.compile(r"(://[^:/@\s]+:)[^@\s]+@")


def redact_text(text: str) -> str:
    """对日志文本中的密码、令牌等敏感信息做脱敏。"""
    if not text:
        return text
    # 先处理 Bearer/JWT，避免 authorization=Bearer xxx 只脱敏到 "Bearer"
    text = _BEARER_PATTERN.sub("Bearer ***", text)
    text = _JWT_PATTERN.sub("***", text)
    text = _QUOTED_KEY_VALUE_PATTERN.sub(r"\1\2\1: \3***\3", text)
    text = _KEY_VALUE_PATTERN.sub(r"\1=***", text)
    text = _URL_PASSWORD_PATTERN.sub(r"\1***@", text)
    return text


class RequestIdFilter(logging.Filter):
    """为日志记录补充 request_id。"""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class RedactingFormatter(logging.Formatter):
    """格式化后统一脱敏，避免密钥进入控制台或文件。"""

    def format(self, record: logging.LogRecord) -> str:
        return redact_text(super().format(record))


def setup_logging() -> None:
    """初始化控制台与文件日志（重复调用是幂等的）。"""
    global _configured
    if _configured:
        return

    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(level)
    request_filter = RequestIdFilter()

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(RedactingFormatter(_LOG_FORMAT, _DATE_FORMAT))
    console.addFilter(request_filter)
    root.addHandler(console)

    log_dir = Path(settings.log_dir)
    if not log_dir.is_absolute():
        log_dir = BACKEND_DIR / log_dir
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_dir / "app.log",
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(RedactingFormatter(_LOG_FORMAT, _DATE_FORMAT))
        file_handler.addFilter(request_filter)
        root.addHandler(file_handler)
    except OSError:  # pragma: no cover - 只读文件系统场景
        root.warning("无法创建日志目录 %s，仅输出到控制台", log_dir)

    for noisy in ("uvicorn.access", "httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _configured = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
