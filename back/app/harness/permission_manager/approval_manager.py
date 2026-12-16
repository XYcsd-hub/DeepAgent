"""
人工审批管理：高风险工具调用生成审批单，由人工 / 管理员决策。

24 表规范中没有 approvals 表，审批单保存在进程内（可由 Redis 扩展）。
每个审批单包含工具名、参数、会话与风险等级，并带过期时间与决策记录。

核心功能：
1. request()：创建审批单并发布 APPROVAL_REQUIRED 事件。
2. get() / list() / pending()：按单号查询、按状态过滤列表与列出待审批单。
3. decide()：通过或拒绝审批单，发布 APPROVAL_DECIDED 事件。
4. attach_result()：记录审批通过后的工具执行结果（只记录一次）。
5. cancel()：撤销一条待审批记录。
6. stats() / snapshot() / clear()：审批统计、审批中心快照与清空（测试隔离用）。

核心流程：
1. 创建审批单（ApprovalManager.request）
登记高风险工具调用
生成 AP 单号并组装工具名、参数、会话、风险等级、过期时间等记录，加锁写入内存存储，发布 APPROVAL_REQUIRED 事件并调用 _persist 持久化。

2. 审批单查询（get / list / pending）
读取审批记录
按单号获取深拷贝记录，按状态过滤并按创建时间倒序列出审批单，pending 复用 list 过滤待处理状态。

3. 人工决策（ApprovalManager.decide）
通过或拒绝审批
校验审批单存在且处于 pending，更新状态、决策人、意见与时间，发布 APPROVAL_DECIDED 事件并持久化。

4. 执行结果回填（attach_result）
记录审批后工具结果
仅在首次回填时写入 execution_result 与 replayed_at，并发布标注 replayed 的 TOOL_CALL 事件。

5. 取消与统计（cancel / stats / snapshot / clear）
维护审批状态视图
cancel 撤销待处理审批单，stats 按状态聚合数量，snapshot 输出审批中心概览与最近 20 条明细，clear 清空内存记录。

6. 事件发布与落库占位（_persist / _publish）
触发事件与持久化
_persist 当前为空实现；_publish 通过 event_manager 发布事件，失败仅记录告警。
"""

from __future__ import annotations

import copy
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.config import settings
from app.core.constants import EventType
from app.core.exceptions import ConflictError, NotFoundError

logger = logging.getLogger(__name__)

# 审批状态：待处理
_STATUS_PENDING = "pending"
# 审批状态：已通过
_STATUS_APPROVED = "approved"
# 审批状态：已拒绝
_STATUS_REJECTED = "rejected"


# 当前 UTC 时间
def _utcnow() -> datetime:
    """当前 UTC 时间。"""
    return datetime.now(timezone.utc)


# 时间转 ISO 字符串
def _iso(moment: datetime | None) -> str | None:
    """时间转 ISO 字符串。"""
    return moment.astimezone(timezone.utc).isoformat() if moment else None


# 审批单管理器（线程安全、进程内单例）
class ApprovalManager:
    """审批单管理器（线程安全、进程内单例）。"""

    # 初始化线程锁、审批单存储与数据库告警标记
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: dict[str, dict[str, Any]] = {}
        self._db_warned = False

    # ------------------------------------------------------------------ 创建
    # 创建审批单并返回审批记录
    def request(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
        agent_name: str | None = None,
        reason: str = "",
        risk_level: str = "medium",
        requested_by: str | None = None,
        role: str | None = None,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        """创建审批单并返回审批记录。"""
        now = _utcnow()
        approval_no = self._make_no(now)
        # 读取审批单过期时长（默认 3600 秒）
        ttl = int(getattr(settings, "approval_ttl_seconds", 3600) or 3600)
        record: dict[str, Any] = {
            "approval_no": approval_no,
            "tool_name": str(tool_name or ""),
            "arguments": dict(arguments or {}),
            "session_id": session_id,
            "agent_name": agent_name,
            "reason": str(reason or ""),
            "risk_level": str(risk_level or "medium"),
            "status": _STATUS_PENDING,
            "requested_by": requested_by or "system",
            "role": str(role) if role else None,
            "run_id": str(run_id) if run_id else None,
            "created_at": _iso(now),
            "updated_at": _iso(now),
            "expires_at": _iso(now + timedelta(seconds=ttl)),
            "decided_by": None,
            "decision_comment": None,
            "decided_at": None,
            "execution_result": None,
            "replayed_at": None,
        }
        # 加锁保存审批单
        with self._lock:
            self._items[approval_no] = record

        # 发布审批请求事件并尝试持久化
        self._publish(
            EventType.APPROVAL_REQUIRED,
            {
                "approval_no": approval_no,
                "tool_name": record["tool_name"],
                "risk_level": record["risk_level"],
                "reason": record["reason"],
                "requested_by": record["requested_by"],
            },
            session_id=session_id,
        )
        self._persist(record)
        logger.info("创建审批单 %s（工具=%s, 风险=%s）", approval_no, tool_name, risk_level)
        return copy.deepcopy(record)

    # ------------------------------------------------------------------ 查询
    # 按审批单号查询
    def get(self, approval_no: str) -> dict[str, Any] | None:
        """按审批单号查询。"""
        with self._lock:
            record = self._items.get(str(approval_no or ""))
            # 返回深拷贝，避免外部修改内部记录
            return copy.deepcopy(record) if record else None

    # 列出审批单（可按状态过滤，按创建时间倒序）
    def list(self, status: str | None = None) -> list[dict[str, Any]]:
        """列出审批单（可按状态过滤，按创建时间倒序）。"""
        with self._lock:
            items = [copy.deepcopy(item) for item in self._items.values()]
        # 按状态过滤
        if status:
            status = str(status)
            items = [item for item in items if item.get("status") == status]
        # 按创建时间倒序排列
        items.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return items

    # 全部待处理审批单
    def pending(self) -> list[dict[str, Any]]:
        """全部待处理审批单。"""
        return self.list(_STATUS_PENDING)

    # ------------------------------------------------------------------ 决策
    # 审批决策（通过 / 拒绝）
    def decide(
        self,
        approval_no: str,
        approved: bool,
        *,
        decided_by: str = "human",
        comment: str | None = None,
    ) -> dict[str, Any]:
        """审批决策（通过/拒绝）。"""
        approval_no = str(approval_no or "")
        with self._lock:
            record = self._items.get(approval_no)
            # 审批单不存在或已处理时抛出业务异常
            if record is None:
                raise NotFoundError(f"审批单不存在: {approval_no}")
            if record.get("status") != _STATUS_PENDING:
                raise ConflictError(f"审批单已处理: {approval_no}")
            now = _utcnow()
            record["status"] = _STATUS_APPROVED if approved else _STATUS_REJECTED
            record["decided_by"] = str(decided_by or "human")
            record["decision_comment"] = comment
            record["decided_at"] = _iso(now)
            record["updated_at"] = _iso(now)
            snapshot = copy.deepcopy(record)

        # 发布审批结果事件并持久化
        self._publish(
            EventType.APPROVAL_DECIDED,
            {
                "approval_no": approval_no,
                "tool_name": snapshot.get("tool_name"),
                "approved": bool(approved),
                "status": snapshot.get("status"),
                "decided_by": snapshot.get("decided_by"),
                "comment": comment,
            },
            session_id=snapshot.get("session_id"),
        )
        self._persist(snapshot)
        logger.info("审批单 %s 已%s", approval_no, "通过" if approved else "拒绝")
        return snapshot

    # 记录审批通过后的工具执行结果（只记录一次）
    def attach_result(self, approval_no: str, result: dict[str, Any]) -> dict[str, Any]:
        """记录审批通过后的工具执行结果（只记录一次）。"""
        approval_no = str(approval_no or "")
        with self._lock:
            record = self._items.get(approval_no)
            if record is None:
                raise NotFoundError(f"审批单不存在: {approval_no}")
            # 首次记录执行结果时写入结果与回放时间，重复调用不改写
            if record.get("execution_result") is None:
                record["execution_result"] = copy.deepcopy(result or {})
                record["replayed_at"] = _iso(_utcnow())
                record["updated_at"] = record["replayed_at"]
            snapshot = copy.deepcopy(record)

        # 发布工具调用回放事件
        self._publish(
            EventType.TOOL_CALL,
            {
                "approval_no": approval_no,
                "tool_name": snapshot.get("tool_name"),
                "replayed": True,
                "success": bool((result or {}).get("success")),
            },
            session_id=snapshot.get("session_id"),
        )
        return snapshot

    # 取消（撤销）一条待审批记录
    def cancel(self, approval_no: str) -> dict[str, Any] | None:
        """取消（撤销）一条待审批记录。"""
        with self._lock:
            record = self._items.get(str(approval_no or ""))
            # 仅待处理的审批单可取消
            if record is None or record.get("status") != _STATUS_PENDING:
                return None
            record["status"] = "cancelled"
            record["updated_at"] = _iso(_utcnow())
            return copy.deepcopy(record)

    # ------------------------------------------------------------------ 快照
    # 审批统计
    def stats(self) -> dict[str, Any]:
        """审批统计。"""
        with self._lock:
            items = list(self._items.values())
        # 按状态聚合数量
        by_status: dict[str, int] = {}
        for item in items:
            key = str(item.get("status") or "unknown")
            by_status[key] = by_status.get(key, 0) + 1
        return {"total": len(items), "by_status": by_status}

    # 审批中心快照（含最近 20 条明细）
    def snapshot(self) -> dict[str, Any]:
        """审批中心快照（含最近 20 条明细）。"""
        items = self.list()
        stats = self.stats()
        return {
            "total": stats["total"],
            "pending": len([item for item in items if item["status"] == _STATUS_PENDING]),
            "approved": len([item for item in items if item["status"] == _STATUS_APPROVED]),
            "rejected": len([item for item in items if item["status"] == _STATUS_REJECTED]),
            "by_status": stats["by_status"],
            "items": items[:20],
        }

    # 清空审批单（测试隔离用）
    def clear(self) -> None:
        """清空审批单（测试隔离用）。"""
        with self._lock:
            self._items.clear()

    # ------------------------------------------------------------------ 内部
    # 生成审批单号：``AP+时间戳+随机后缀``
    @staticmethod
    def _make_no(now: datetime) -> str:
        """生成审批单号：``AP+时间戳+随机后缀``。"""
        return f"AP{now.strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:4].upper()}"

    # 保存审批单到数据库（当前无 approvals 表，占位实现）
    def _persist(self, record: dict[str, Any]) -> None:
        """24 表规范中没有 approvals 表；审批单保存在进程内/Redis。"""
        return None

    # 发布审批事件（失败仅告警）
    @staticmethod
    def _publish(
        event_type: str, payload: dict[str, Any], *, session_id: str | None = None
    ) -> None:
        """发布审批事件（失败仅告警）。"""
        try:
            from app.harness.event_manager.event_manager import event_manager

            event_manager.publish(
                event_type, payload, source="approval_manager", session_id=session_id
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("审批事件发布失败(%s): %s", event_type, exc)


# 全局单例
approval_manager = ApprovalManager()
