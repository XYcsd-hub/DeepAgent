"""
任务调度与并发控制：信号量限流、超时控制、取消与状态快照。

核心功能：
1. 使用 ``asyncio.Semaphore`` 限制并发度（默认取 settings.max_concurrent_tasks）；
2. 每个任务记录 pending/running/succeeded/failed/cancelled 状态、排队耗时与执行耗时；
3. 超时由 ``asyncio.wait_for`` 控制，取消支持跨线程安全触发；
4. 状态变化发布 task.started / task.completed / task.failed 事件并写入 metrics；
5. 提供单个任务查询、任务快照、按状态统计与历史记录裁剪能力。

工作流程：run() 登记 pending -> 获取信号量 -> 标记 running 并发布事件
-> 在超时限制内执行协程 -> finally 收尾更新状态、释放信号量并发布结果事件。

核心流程：
1. 任务登记与排队（TaskScheduler.run）
登记 pending 并等待并发槽位
初始化任务记录为 pending，调用 _get_semaphore 获取当前事件循环的信号量并 await acquire，排队取消时记为 cancelled 并抛出。

2. 运行与超时控制（run）
在限流下执行协程
获取信号量后标记 running、记录任务句柄与事件循环，发布 TASK_STARTED 事件，使用 asyncio.wait_for 执行 coro_factory 并区分成功、取消、超时与异常。

3. 收尾与事件发布（_finish / _publish）
更新终态并释放资源
写入最终状态、耗时与错误，清理任务引用并调用 _trim_records 裁剪历史，记录 metrics 并发布 TASK_COMPLETED 或 TASK_FAILED 事件，最后释放信号量。

4. 取消任务（TaskScheduler.cancel）
跨线程安全取消
查询任务记录，排队中的任务直接改为 cancelled，运行中的任务通过所属事件循环 call_soon_threadsafe 调用 task.cancel。

5. 状态查询与快照（is_running / get / snapshot / stats）
观测调度状态
提供单任务查询、运行/排队统计、可用槽位与最近 50 条任务快照，以及按状态聚合与平均耗时统计。
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, TypeVar

from app.core.config import settings
from app.core.constants import EventType, TaskStatus

logger = logging.getLogger(__name__)

T = TypeVar("T")

_MAX_RECORDS = 200


# 获取当前 UTC ISO 时间字符串
def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


# 并发任务调度器
class TaskScheduler:
    """并发任务调度器（进程内单例）。"""

    # ---- 初始化并发上限、锁与任务记录容器
    def __init__(self, max_concurrency: int | None = None) -> None:
        configured = int(getattr(settings, "max_concurrent_tasks", 5) or 5)
        self._max_concurrency = max(1, int(max_concurrency or configured))
        self._lock = threading.RLock()
        # 事件循环 -> 信号量（兼容多个事件循环，例如测试）
        self._semaphores: dict[int, asyncio.Semaphore] = {}
        self._records: dict[str, dict[str, Any]] = {}
        self._tasks: dict[str, "asyncio.Task[Any]"] = {}
        self._loops: dict[str, asyncio.AbstractEventLoop] = {}

    # ------------------------------------------------------------------ 属性
    # 读取最大并发数
    @property
    def max_concurrency(self) -> int:
        """最大并发数。"""
        with self._lock:
            return self._max_concurrency

    # 设置最大并发数
    @max_concurrency.setter
    def max_concurrency(self, value: int) -> None:
        """调整最大并发数（对已创建的信号量生效需在下个事件循环）。"""
        with self._lock:
            self._max_concurrency = max(1, int(value or 1))
            # 清空旧信号量，下次获取时按新上限重建
            self._semaphores.clear()

    # ------------------------------------------------------------------ 执行
    # 在并发限制内执行协程工厂
    async def run(
        self, task_no: str, coro_factory: Callable[[], Awaitable[T]]
    ) -> T:
        """在并发限制内执行协程工厂，返回协程结果（异常原样抛出）。"""
        task_no = str(task_no or uuid.uuid4().hex)
        timeout = max(1, int(getattr(settings, "task_timeout_seconds", 300) or 300))
        semaphore = self._get_semaphore()
        pending_started = time.perf_counter()

        with self._lock:
            record = self._records.setdefault(task_no, {})
            record.update(
                {
                    "task_no": task_no,
                    "status": TaskStatus.PENDING,
                    "created_at": record.get("created_at") or _utcnow_iso(),
                    "started_at": None,
                    "finished_at": None,
                    "duration_ms": 0.0,
                    "queue_ms": 0.0,
                    "error": None,
                    "timeout": timeout,
                }
            )

        # 排队等待信号量；排队期间被取消也要登记为 cancelled
        try:
            await semaphore.acquire()
        except asyncio.CancelledError:
            self._finish(task_no, TaskStatus.CANCELLED, "任务在排队时被取消", 0.0)
            raise

        queue_ms = (time.perf_counter() - pending_started) * 1000
        started = time.perf_counter()
        loop = asyncio.get_running_loop()
        current = asyncio.current_task()

        with self._lock:
            record = self._records.setdefault(task_no, {})
            record.update(
                {
                    "status": TaskStatus.RUNNING,
                    "started_at": _utcnow_iso(),
                    "queue_ms": round(queue_ms, 2),
                }
            )
            # 保存任务句柄与所属事件循环，供 cancel() 跨线程安全取消
            if current is not None:
                self._tasks[task_no] = current
            self._loops[task_no] = loop

        self._publish(
            EventType.TASK_STARTED,
            {"task_no": task_no, "timeout": timeout, "queue_ms": round(queue_ms, 2)},
            task_no,
        )

        status = TaskStatus.FAILED
        error: str | None = None
        try:
            # 使用 wait_for 实现任务级超时，并延迟调用协程工厂
            result = await asyncio.wait_for(coro_factory(), timeout=timeout)
            status = TaskStatus.SUCCEEDED
            return result
        except asyncio.CancelledError:
            status = TaskStatus.CANCELLED
            error = "任务已取消"
            raise
        except asyncio.TimeoutError:
            status = TaskStatus.FAILED
            error = f"任务执行超时（>{timeout}s）"
            raise
        except Exception as exc:
            status = TaskStatus.FAILED
            error = str(exc) or type(exc).__name__
            raise
        finally:
            # 收尾：记录最终状态并释放并发信号量
            duration = (time.perf_counter() - started) * 1000
            self._finish(task_no, status, error, duration)
            semaphore.release()

    # 直接执行已创建的协程
    async def run_coro(self, task_no: str, coro: Awaitable[T]) -> T:
        """直接执行已创建的协程（便捷方法）。"""
        return await self.run(task_no, lambda: coro)

    # ------------------------------------------------------------------ 取消
    # 取消指定任务（支持跨线程安全触发）
    def cancel(self, task_no: str) -> bool:
        """取消任务；返回是否成功发出取消请求。"""
        task_no = str(task_no or "")
        with self._lock:
            record = self._records.get(task_no)
            task = self._tasks.get(task_no)
            loop = self._loops.get(task_no)
            if record is None:
                return False
            if task is None or task.done():
                # 尚未真正开始执行（仍在排队）时直接修改状态即可
                if record.get("status") == TaskStatus.PENDING:
                    record["status"] = TaskStatus.CANCELLED
                    record["finished_at"] = _utcnow_iso()
                    record["error"] = "任务在排队时被取消"
                    return True
                return False
        try:
            # 通过所属事件循环线程安全地取消 asyncio.Task
            if loop is not None and not loop.is_closed():
                loop.call_soon_threadsafe(task.cancel)
            else:  # pragma: no cover - 无事件循环时直接取消
                task.cancel()
            return True
        except Exception as exc:  # pragma: no cover
            logger.warning("取消任务失败(%s): %s", task_no, exc)
            return False

    # ------------------------------------------------------------------ 查询
    # 判断任务是否正在运行
    def is_running(self, task_no: str) -> bool:
        """任务是否正在运行。"""
        with self._lock:
            record = self._records.get(str(task_no or ""))
            return bool(record and record.get("status") == TaskStatus.RUNNING)

    # 获取单个任务状态记录
    def get(self, task_no: str) -> dict[str, Any] | None:
        """获取单个任务状态。"""
        with self._lock:
            record = self._records.get(str(task_no or ""))
            return dict(record) if record else None

    # 获取任务状态快照
    def snapshot(self) -> dict[str, Any]:
        """任务状态快照。

        返回：``{"running": int, "pending": int, "max_concurrency": int, "tasks": [...]}``
        """
        with self._lock:
            records = [dict(item) for item in self._records.values()]
            max_concurrency = self._max_concurrency
        running = sum(
            1 for item in records if item.get("status") == TaskStatus.RUNNING
        )
        pending = sum(
            1 for item in records if item.get("status") == TaskStatus.PENDING
        )
        records.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return {
            "running": running,
            "pending": pending,
            "max_concurrency": max_concurrency,
            "available_slots": max(0, max_concurrency - running),
            "total": len(records),
            "tasks": records[:50],
        }

    # 按状态统计任务数量与平均耗时
    def stats(self) -> dict[str, Any]:
        """按状态统计任务数量与平均耗时。"""
        with self._lock:
            records = [dict(item) for item in self._records.values()]
        by_status: dict[str, int] = {}
        durations: list[float] = []
        for item in records:
            key = str(item.get("status") or "unknown")
            by_status[key] = by_status.get(key, 0) + 1
            if item.get("status") in TaskStatus.TERMINAL:
                durations.append(float(item.get("duration_ms") or 0))
        return {
            "total": len(records),
            "by_status": by_status,
            "avg_duration_ms": round(sum(durations) / len(durations), 2)
            if durations
            else 0.0,
            "max_concurrency": self.max_concurrency,
        }

    # 清空任务记录
    def clear(self) -> None:
        """清空任务记录（测试隔离用）。"""
        with self._lock:
            self._records.clear()
            self._tasks.clear()
            self._loops.clear()

    # ------------------------------------------------------------------ 内部
    # 获取当前事件循环对应的信号量
    def _get_semaphore(self) -> asyncio.Semaphore:
        """获取当前事件循环对应的信号量。"""
        loop = asyncio.get_running_loop()
        key = id(loop)
        with self._lock:
            semaphore = self._semaphores.get(key)
            if semaphore is None:
                semaphore = asyncio.Semaphore(self._max_concurrency)
                self._semaphores[key] = semaphore
            return semaphore

    # 任务收尾处理
    def _finish(
        self, task_no: str, status: str, error: str | None, duration_ms: float
    ) -> None:
        """收尾：更新记录、清理引用、记录指标并发布事件。"""
        with self._lock:
            record = self._records.get(task_no)
            if record is not None:
                record.update(
                    {
                        "status": status,
                        "finished_at": _utcnow_iso(),
                        "duration_ms": round(float(duration_ms or 0), 2),
                        "error": error,
                    }
                )
            self._tasks.pop(task_no, None)
            self._loops.pop(task_no, None)
            self._trim_records()

        try:
            from app.monitor.metrics import metrics

            metrics.record_task(status, duration_ms)
        except Exception:  # pragma: no cover
            pass

        # 成功发布 task.completed，其余终态统一发布 task.failed
        event_type = (
            EventType.TASK_COMPLETED
            if status == TaskStatus.SUCCEEDED
            else EventType.TASK_FAILED
        )
        self._publish(
            event_type,
            {
                "task_no": task_no,
                "status": status,
                "duration_ms": round(float(duration_ms or 0), 2),
                "error": error,
            },
            task_no,
        )

    # 裁剪历史任务记录
    def _trim_records(self) -> None:
        """限制历史任务记录数量，避免内存增长。"""
        if len(self._records) <= _MAX_RECORDS:
            return
        finished = [
            (key, value)
            for key, value in self._records.items()
            if value.get("status") in TaskStatus.TERMINAL
        ]
        finished.sort(key=lambda item: str(item[1].get("finished_at") or ""))
        for key, _ in finished[: max(0, len(self._records) - _MAX_RECORDS)]:
            self._records.pop(key, None)

    # 发布任务事件
    @staticmethod
    def _publish(event_type: str, payload: dict[str, Any], task_no: str) -> None:
        """发布任务事件（失败仅告警）。"""
        try:
            from app.harness.event_manager.event_manager import event_manager

            event_manager.publish(
                event_type,
                payload,
                source="task_scheduler",
                correlation_id=task_no,
                session_id=payload.get("session_id"),
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("任务事件发布失败(%s): %s", event_type, exc)


# 全局单例：其它模块直接 ``from app.harness.runtime.task_scheduler import task_scheduler``
task_scheduler = TaskScheduler()
