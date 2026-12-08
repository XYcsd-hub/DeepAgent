"""SSE 事件推送：把事件字典格式化为 ``text/event-stream`` 报文。

FastAPI 的 ``StreamingResponse`` 采用延迟导入，保证在未安装 Web 框架的
纯脚本环境下也能安全导入本模块。
"""

from __future__ import annotations

import json
import logging
from typing import Any, AsyncIterator

from app.harness.event_manager.event_schema import EventDict

logger = logging.getLogger(__name__)

_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


class SSEHandler:
    """SSE 报文格式化与响应构造工具。"""

    @staticmethod
    def format(event: EventDict) -> str:
        """把事件格式化为 SSE 报文。

        形如::

            id: <事件ID>
            event: message
            data: {"type": "...", ...}

        """
        payload = json.dumps(event, ensure_ascii=False, default=str)
        return (
            f"id: {event.get('id', '')}\n"
            "event: message\n"
            f"data: {payload}\n\n"
        )

    @staticmethod
    def format_payload(event_type: str, data: dict[str, Any] | None = None) -> str:
        """构造一条指定 ``event`` 名称的 SSE 报文（心跳/错误等场景）。"""
        payload = json.dumps(data or {}, ensure_ascii=False, default=str)
        return f"event: {event_type}\ndata: {payload}\n\n"

    @staticmethod
    def heartbeat() -> str:
        """SSE 心跳注释行，用于保持连接。"""
        return ": heartbeat\n\n"

    @staticmethod
    async def iterate(source: AsyncIterator[EventDict]) -> AsyncIterator[str]:
        """把事件异步迭代器转换为 SSE 字符串流，异常时推送 error 事件。"""
        try:
            async for event in source:
                yield SSEHandler.format(event)
        except Exception as exc:  # pragma: no cover - 网络中断等
            logger.warning("SSE 事件流异常结束: %s", exc)
            yield SSEHandler.format_payload(
                "error", {"type": "error", "message": str(exc)}
            )

    @staticmethod
    def stream_response(source: AsyncIterator[EventDict]) -> Any:
        """构造 FastAPI ``StreamingResponse``（从事件异步迭代器出发）。"""
        from fastapi.responses import StreamingResponse

        return StreamingResponse(
            SSEHandler.iterate(source),
            media_type="text/event-stream",
            headers=dict(_SSE_HEADERS),
        )


# 便于直接引用
sse_handler = SSEHandler()
