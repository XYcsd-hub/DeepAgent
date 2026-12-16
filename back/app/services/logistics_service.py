"""物流服务：logistics 表的查询、追踪与异常上报。

24 表结构：
- 运单号 logistics_no；
- 状态 shipping_status；
- 轨迹、当前位置、异常标记、预计送达等统一存放在 tracking_info（JSONB）。

核心功能：
1. 物流查询：分页筛选查询物流单、按 ID 获取详情。
2. 轨迹追踪：按运单号（兼容订单号）查询轨迹，解析 tracking_info 中的事件与状态。
3. 物流分析：计算停滞时长、判断异常类型并生成处理建议与知识引用。
4. 创建与异常上报：新建物流单，登记异常事件并更新物流状态。

核心流程：
1. 物流查询（LogisticsService.list_logistics / get_logistics）
分页与详情读取
按状态、订单、客户、登录用户、异常标记与关键字过滤物流单，关键字匹配运单号、承运商、当前位置与订单号；按 ID 获取详情。

2. 轨迹追踪（LogisticsService.track）
解析运单轨迹
按运单号查询物流单，未命中时以订单号反查最新物流单，并从 tracking_info 解析事件列表、当前位置、异常标记与预计送达时间。

3. 物流分析（LogisticsService.analyze / _latest_event_time / _analysis_knowledge）
判断异常并生成建议
计算距最新轨迹事件的停滞时长，按丢件 > 异常 > 延误 > 停滞判定异常类型，输出摘要、处理建议并检索知识库引用（不可用时降级）。

4. 创建与上报异常（LogisticsService.create_logistics / report_issue）
写入物流数据
校验订单存在与运单号唯一后创建物流单；上报异常时向 tracking_info 追加异常事件、置 is_abnormal=True 并更新 shipping_status 为 exception 或 delayed。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.database.postgres.models import Customer, Logistics, Order
from app.database.postgres.repositories.base import BaseRepository
from app.schemas.logistics import (
    LogisticsAnalysisOut,
    LogisticsCreate,
    LogisticsOut,
    ReportIssueRequest,
    ReportIssueResponse,
    TrackingResponse,
)


# 各异常类型对应的默认处理建议
_ANALYSIS_SUGGESTIONS: dict[str, list[str]] = {
    "lost": [
        "立即向承运商发起丢件核查并登记理赔",
        "主动联系客户说明进展，提出补发或退款方案",
        "同步创建工单，承诺 24 小时内给出结论",
    ],
    "exception": [
        "联系承运商确认异常详情与恢复时间",
        "向客户同步异常原因和预计送达时间",
        "超 24 小时未恢复时启动补发或补偿流程",
    ],
    "delay": [
        "联系承运商催促派送并核实延误原因",
        "向客户同步最新轨迹与预计送达时间",
        "延误超过 48 小时时按标准提供补偿",
    ],
    "stale": [
        "联系承运商核实包裹当前位置与状态",
        "向客户说明已加急核实，避免重复催问",
        "若 24 小时内仍无更新，按异常流程升级处理",
    ],
    "none": [
        "物流状态正常，按预计送达时间跟进即可",
        "客户催件时同步最新轨迹与预计送达时间",
    ],
}


# 物流数据访问仓库
class LogisticsRepository(BaseRepository[Logistics]):
    """物流数据访问。"""

    model = Logistics


# 物流业务服务
class LogisticsService:
    """物流业务逻辑。"""

    # 初始化物流服务，保存数据库会话与仓库
    def __init__(self, db: Session) -> None:
        """初始化物流服务。"""
        self.db = db
        self.repo = LogisticsRepository(db)

    # ------------------------------------------------------------------ 查询
    # 分页查询物流单
    def list_logistics(
        self,
        *,
        page: int = 1,
        page_size: int = 10,
        status: str | None = None,
        order_id: int | None = None,
        customer_id: int | None = None,
        user_id: int | None = None,
        is_abnormal: bool | None = None,
        keyword: str | None = None,
    ) -> tuple[Sequence[Logistics], int]:
        """分页查询物流单，支持状态、订单、客户与关键字过滤。"""
        conditions: list[Any] = []
        stmt = (
            select(Logistics)
            .join(Order, Order.id == Logistics.order_id, isouter=True)
            .join(Customer, Customer.id == Order.customer_id, isouter=True)
        )
        count_stmt = (
            select(func.count(Logistics.id))
            .select_from(Logistics)
            .join(Order, Order.id == Logistics.order_id, isouter=True)
            .join(Customer, Customer.id == Order.customer_id, isouter=True)
        )

        if status:
            conditions.append(Logistics.shipping_status == status)
        if order_id is not None:
            conditions.append(Logistics.order_id == order_id)
        if customer_id is not None:
            conditions.append(Order.customer_id == customer_id)
        if user_id is not None:
            conditions.append(Customer.account_user_id == user_id)
        # 异常标记存放在 tracking_info JSONB 字段中，需按布尔值查询
        if is_abnormal is not None:
            conditions.append(
                func.coalesce(
                    Logistics.tracking_info["is_abnormal"].as_boolean(), False
                )
                == is_abnormal
            )
        # 关键字匹配运单号、承运商、当前位置或订单号
        if keyword:
            pattern = f"%{keyword.strip()}%"
            conditions.append(
                or_(
                    Logistics.logistics_no.ilike(pattern),
                    Logistics.carrier.ilike(pattern),
                    func.coalesce(
                        Logistics.tracking_info["current_location"].as_string(), ""
                    ).ilike(pattern),
                    Order.order_no.ilike(pattern),
                )
            )

        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)
        total = self.db.execute(count_stmt).scalar_one()
        stmt = (
            stmt.order_by(Logistics.id.desc())
            .offset((max(page, 1) - 1) * page_size)
            .limit(page_size)
        )
        return self.db.execute(stmt).scalars().all(), total

    # 按 ID 获取物流单，不存在时抛出 404
    def get_logistics(self, logistics_id: int) -> Logistics:
        """按 ID 获取物流单。"""
        return self.repo.get_or_404(logistics_id, f"物流单不存在: {logistics_id}")

    # 把物流单 ORM 对象转换为输出模型
    def to_out(self, logistics: Logistics) -> LogisticsOut:
        return LogisticsOut.model_validate(logistics)

    # 按运单号或订单号追踪物流轨迹
    def track(self, logistics_no: str) -> TrackingResponse:
        """按运单号查询轨迹；也兼容传入订单号。"""
        keyword = logistics_no.strip()
        logistics = self.repo.get_by(logistics_no=keyword)
        order_no: str | None = None

        # 运单号未命中时，尝试按订单号反查其最新物流单
        if logistics is None:
            order = self.db.execute(
                select(Order).where(Order.order_no == keyword).limit(1)
            ).scalar_one_or_none()
            if order is not None:
                order_no = order.order_no
                logistics = self.db.execute(
                    select(Logistics)
                    .where(Logistics.order_id == order.id)
                    .order_by(Logistics.id.desc())
                    .limit(1)
                ).scalar_one_or_none()

        if logistics is None:
            raise NotFoundError(f"未找到物流信息: {keyword}")

        # 补充订单号信息
        if order_no is None:
            order = self.db.get(Order, logistics.order_id)
            order_no = order.order_no if order else None

        info = dict(logistics.tracking_info or {})
        return TrackingResponse(
            logistics_id=logistics.id,
            logistics_no=logistics.logistics_no,
            order_id=logistics.order_id,
            order_no=order_no,
            carrier=logistics.carrier,
            shipping_status=logistics.shipping_status,
            shipping_address=logistics.shipping_address,
            shipped_at=logistics.shipped_at,
            delivered_at=logistics.delivered_at,
            tracking_info=info,
            events=list(info.get("events") or []),
            is_abnormal=bool(info.get("is_abnormal", False)),
            current_location=info.get("current_location"),
            estimated_delivery_at=info.get("estimated_delivery_at"),
        )

    # ------------------------------------------------------------------ 分析
    # 分析物流状态并给出处理建议
    def analyze(self, logistics_id: int) -> LogisticsAnalysisOut:
        """分析物流状态：停滞时长、异常类型、处理建议与知识引用。"""
        logistics = self.get_logistics(logistics_id)
        tracking = self.track(logistics.logistics_no)
        events = list(tracking.events or [])
        # 计算距最新轨迹事件的停滞小时数
        latest_at = self._latest_event_time(events)
        stale_hours: float | None = None
        if latest_at is not None:
            stale_hours = round(
                max(
                    0.0,
                    (datetime.now(timezone.utc) - latest_at).total_seconds() / 3600,
                ),
                1,
            )

        status = (logistics.shipping_status or "").lower()
        info = dict(logistics.tracking_info or {})
        # 状态异常、显式异常标记或停滞超 48 小时均视为物流异常
        is_abnormal = (
            status in {"delayed", "exception", "lost"}
            or bool(tracking.is_abnormal)
            or bool(info.get("is_abnormal"))
            or (stale_hours is not None and stale_hours > 48)
        )

        # 按优先级判定异常类型：丢件 > 异常 > 延误 > 停滞
        abnormal_type = "none"
        has_lost_event = any(
            str(event.get("issue_type") or "").lower() == "lost" for event in events
        )
        if status == "lost" or has_lost_event:
            abnormal_type = "lost"
        elif status == "exception":
            abnormal_type = "exception"
        elif status == "delayed":
            abnormal_type = "delay"
        elif is_abnormal:
            abnormal_type = "stale"

        # 拼接文字摘要
        summary = (
            f"运单 {logistics.logistics_no}（{logistics.carrier or '未知承运商'}）"
            f"当前状态：{status or 'unknown'}"
        )
        if stale_hours is not None:
            summary += f"，最新轨迹距现在 {stale_hours} 小时"
        summary += "。"
        if is_abnormal:
            summary += f"系统判断存在物流异常（{abnormal_type}）。"

        suggestions = list(_ANALYSIS_SUGGESTIONS.get(abnormal_type, []))
        knowledge_refs, knowledge_used = self._analysis_knowledge(logistics)
        if knowledge_used:
            suggestions.append("参考知识库中的物流异常处理规范")

        return LogisticsAnalysisOut(
            logistics_id=logistics.id,
            logistics_no=logistics.logistics_no,
            order_id=logistics.order_id,
            shipping_status=logistics.shipping_status,
            analysis={
                "is_abnormal": is_abnormal,
                "abnormal_type": abnormal_type,
                "stale_hours": stale_hours,
                "status": status or "unknown",
                "current_location": tracking.current_location,
                "latest_event_at": latest_at.isoformat() if latest_at else None,
                "summary": summary,
            },
            suggestions=suggestions[:4],
            knowledge_refs=knowledge_refs,
            knowledge_used=knowledge_used,
            generated_at=datetime.now(timezone.utc),
        )

    # 从轨迹事件中解析最新事件时间
    @staticmethod
    def _latest_event_time(events: Sequence[dict[str, Any]]) -> datetime | None:
        """取最新轨迹事件时间；解析失败返回 None。"""
        # 倒序遍历，取最近一条可解析的时间
        for event in reversed(list(events)):
            if not isinstance(event, dict):
                continue
            raw = event.get("time") or event.get("timestamp")
            if not raw:
                continue
            try:
                parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            except (TypeError, ValueError):
                continue
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed
        return None

    # 检索物流异常相关知识
    def _analysis_knowledge(
        self, logistics: Logistics
    ) -> tuple[list[dict[str, Any]], bool]:
        """检索物流异常知识；知识库不可用时静默降级。"""
        try:
            from app.schemas.knowledge import KnowledgeSearchRequest
            from app.services import knowledge_service

            search_result = knowledge_service.search(
                KnowledgeSearchRequest(
                    query=(
                        f"{logistics.logistics_no} 物流异常 "
                        f"{logistics.carrier or ''}".strip()
                    ),
                    top_k=3,
                )
            )
        except Exception:  # pragma: no cover - 依赖 Milvus/知识库环境
            return [], False

        # 知识库降级时不返回引用
        if isinstance(search_result, dict):
            if search_result.get("degraded"):
                return [], False
            hits = search_result.get("items") or []
        else:
            hits = search_result

        refs: list[dict[str, Any]] = []
        for hit in hits or []:
            if not isinstance(hit, dict):
                continue
            refs.append(
                {
                    "title": hit.get("title") or hit.get("file_name"),
                    "score": hit.get("score", 0.0),
                }
            )
        return refs, bool(refs)

    # ------------------------------------------------------------------ 写入
    # 创建物流单
    def create_logistics(self, payload: LogisticsCreate) -> Logistics:
        """创建物流单（内部/工具使用）。"""
        order = self.db.get(Order, payload.order_id)
        if order is None:
            raise NotFoundError(f"订单不存在: {payload.order_id}")
        # 未提供运单号时自动生成，并校验运单号唯一
        logistics_no = (payload.logistics_no or "").strip() or self._generate_no()
        if self.repo.get_by(logistics_no=logistics_no) is not None:
            raise ConflictError("物流单号已存在")
        logistics = Logistics(
            order_id=order.id,
            logistics_no=logistics_no,
            carrier=payload.carrier,
            shipping_status=payload.shipping_status,
            shipping_address=payload.shipping_address,
            shipped_at=payload.shipped_at,
            delivered_at=payload.delivered_at,
            tracking_info=payload.tracking_info,
        )
        self.db.add(logistics)
        self.db.commit()
        self.db.refresh(logistics)
        return logistics

    # 上报物流异常事件
    def report_issue(
        self, logistics_id: int, payload: ReportIssueRequest
    ) -> ReportIssueResponse:
        """上报物流异常：写入 tracking_info 并更新 shipping_status。"""
        logistics = self.get_logistics(logistics_id)
        occurred_at = payload.occurred_at or datetime.now(timezone.utc)
        info = dict(logistics.tracking_info or {})
        events = list(info.get("events") or [])
        location = payload.location or info.get("current_location")
        # 追加一条异常轨迹事件
        events.append(
            {
                "time": occurred_at.isoformat(),
                "timestamp": occurred_at.isoformat(),
                "location": location,
                "status": "exception",
                "issue_type": payload.issue_type,
                "description": f"[{payload.issue_type}] {payload.description}",
            }
        )
        info["events"] = events
        info["is_abnormal"] = True
        if location:
            info["current_location"] = location
        logistics.tracking_info = info
        # 丢件记为 exception，其余异常记为 delayed
        logistics.shipping_status = (
            "exception" if payload.issue_type == "lost" else "delayed"
        )
        self.db.commit()
        self.db.refresh(logistics)
        return ReportIssueResponse(
            logistics_id=logistics.id,
            logistics_no=logistics.logistics_no,
            is_abnormal=True,
            shipping_status=logistics.shipping_status,
            events=events,
            tracking_info=info,
            message="物流异常已上报",
        )

    # ------------------------------------------------------------------ 内部
    # 生成唯一运单号
    @staticmethod
    def _generate_no() -> str:
        now = datetime.now(timezone.utc)
        return f"LG{now:%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}"
