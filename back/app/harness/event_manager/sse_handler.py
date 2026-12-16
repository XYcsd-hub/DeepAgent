"""SSE 事件推送：把事件字典格式化为 ``text/event-stream`` 报文。

职责说明：
负责把事件总线产出的事件转换为浏览器可消费的 SSE（Server-Sent Events）数据流，
用于前端实时展示任务进度、Agent 思考过程、工具调用与审批状态。
实现了五个核心功能：
1. 标准报文格式化：把事件字典转换为带 id / event / data 的 SSE 报文。
2. 自定义事件报文：构造心跳、错误等指定事件名的报文。
3. 心跳保持：提供 SSE 注释行，防止连接被代理或浏览器断开。
4. 异步流适配：把事件异步迭代器转换为 SSE 字符串流，异常时推送 error 事件。
5. 流式响应构造：延迟导入 FastAPI 并构造 StreamingResponse 响应对象。

FastAPI 的 ``StreamingResponse`` 采用延迟导入，保证在未安装 Web 框架的
纯脚本环境下也能安全导入本模块。

核心流程：
1. 标准事件报文（SSEHandler.format）
序列化事件为 SSE 报文
把事件字典按 JSON 序列化（保留中文、default=str），拼接 id、event: message 与 data 行生成以空行结尾的报文。

2. 自定义事件报文（SSEHandler.format_payload）
构造指定事件名报文
接收事件名与数据字典，拼接 event 与 data 两行，用于心跳、错误等自定义 SSE 事件。

3. 心跳保持（SSEHandler.heartbeat）
维持长连接
返回 SSE 注释行 ``: heartbeat``，用于防止代理或浏览器断开空闲连接。

4. 异步流适配（SSEHandler.iterate）
转换事件迭代器
异步遍历事件源并逐条调用 format 输出，捕获异常时记录日志并推送一条 error 事件报文。

5. 流式响应构造（SSEHandler.stream_response）
生成 FastAPI 响应
延迟导入 StreamingResponse，以 iterate 生成的字符串流、text/event-stream 媒体类型和无缓存响应头构造响应对象。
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


# SSE 报文格式化与响应构造工具
class SSEHandler:
    """SSE 报文格式化与响应构造工具。"""

    # 把事件字典格式化为标准 SSE 报文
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

    # 构造指定事件名称的 SSE 报文（心跳/错误等场景）
    @staticmethod
    def format_payload(event_type: str, data: dict[str, Any] | None = None) -> str:
        """构造一条指定 ``event`` 名称的 SSE 报文（心跳/错误等场景）。"""
        payload = json.dumps(data or {}, ensure_ascii=False, default=str)
        return f"event: {event_type}\ndata: {payload}\n\n"

    # 生成 SSE 心跳注释行，用于保持长连接
    @staticmethod
    def heartbeat() -> str:
        """SSE 心跳注释行，用于保持连接。"""
        return ": heartbeat\n\n"

    # 把事件异步迭代器转换为 SSE 字符串流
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

    # 构造 FastAPI 流式响应对象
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
