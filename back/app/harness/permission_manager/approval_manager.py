"""人工审批管理：高风险工具调用生成审批单，由人工/管理员决策。

24 表规范中没有 approvals 表，审批单保存在进程内（可由 Redis 扩展）。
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

_STATUS_PENDING = "pending"
_STATUS_APPROVED = "approved"
_STATUS_REJECTED = "rejected"


def _utcnow() -> datetime:
    """当前 UTC 时间。"""
    return datetime.now(timezone.utc)


def _iso(moment: datetime | None) -> str | None:
    """时间转 ISO 字符串。"""
    return moment.astimezone(timezone.utc).isoformat() if moment else None


class ApprovalManager:
    """审批单管理器（线程安全、进程内单例）。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: dict[str, dict[str, Any]] = {}
        self._db_warned = False

    # ------------------------------------------------------------------ 创建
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
        with self._lock:
            self._items[approval_no] = record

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
    def get(self, approval_no: str) -> dict[str, Any] | None:
        """按审批单号查询。"""
        with self._lock:
            record = self._items.get(str(approval_no or ""))
            return copy.deepcopy(record) if record else None

    def list(self, status: str | None = None) -> list[dict[str, Any]]:
        """列出审批单（可按状态过滤，按创建时间倒序）。"""
        with self._lock:
            items = [copy.deepcopy(item) for item in self._items.values()]
        if status:
            status = str(status)
            items = [item for item in items if item.get("status") == status]
        items.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return items

    def pending(self) -> list[dict[str, Any]]:
        """全部待处理审批单。"""
        return self.list(_STATUS_PENDING)

    # ------------------------------------------------------------------ 决策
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

    def attach_result(self, approval_no: str, result: dict[str, Any]) -> dict[str, Any]:
        """记录审批通过后的工具执行结果（只记录一次）。"""
        approval_no = str(approval_no or "")
        with self._lock:
            record = self._items.get(approval_no)
            if record is None:
                raise NotFoundError(f"审批单不存在: {approval_no}")
            if record.get("execution_result") is None:
                record["execution_result"] = copy.deepcopy(result or {})
                record["replayed_at"] = _iso(_utcnow())
                record["updated_at"] = record["replayed_at"]
            snapshot = copy.deepcopy(record)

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

    def cancel(self, approval_no: str) -> dict[str, Any] | None:
        """取消（撤销）一条待审批记录。"""
        with self._lock:
            record = self._items.get(str(approval_no or ""))
            if record is None or record.get("status") != _STATUS_PENDING:
                return None
            record["status"] = "cancelled"
            record["updated_at"] = _iso(_utcnow())
            return copy.deepcopy(record)

    # ------------------------------------------------------------------ 快照
    def stats(self) -> dict[str, Any]:
        """审批统计。"""
        with self._lock:
            items = list(self._items.values())
        by_status: dict[str, int] = {}
        for item in items:
            key = str(item.get("status") or "unknown")
            by_status[key] = by_status.get(key, 0) + 1
        return {"total": len(items), "by_status": by_status}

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

    def clear(self) -> None:
        """清空审批单（测试隔离用）。"""
        with self._lock:
            self._items.clear()

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _make_no(now: datetime) -> str:
        """生成审批单号：``AP+时间戳+随机后缀``。"""
        return f"AP{now.strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:4].upper()}"

    def _persist(self, record: dict[str, Any]) -> None:
        """24 表规范中没有 approvals 表；审批单保存在进程内/Redis。"""
        return None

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
