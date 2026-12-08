"""投诉服务：complaints 表的记录、规则分析（可选 LLM）与处理。

严格使用 24 表字段：complaint_no、customer_id、order_id、ticket_id、
complaint_type、complaint_content、severity、status、handler_id、resolution、
resolved_at。分析结果只在接口响应中返回，不写入数据库。
"""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.constants import Roles
from app.core.exceptions import BusinessError, ForbiddenError, NotFoundError
from app.database.postgres.models import (
    Complaint,
    Customer,
    Logistics,
    Order,
    Refund,
    User,
)
from app.database.postgres.repositories.base import BaseRepository
from app.dependencies import user_roles
from app.schemas.complaint import (
    ComplaintAnalyzeResponse,
    ComplaintCreate,
    ComplaintHandleRequest,
    ComplaintHandleResponse,
    ComplaintSolutionResponse,
    ComplaintTrackingOut,
    ComplaintUpdate,
)
from app.schemas.ticket import TicketLogOut, TicketOut

_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "logistics": ["物流", "快递", "运输", "发货", "签收", "派送", "包裹", "运单", "丢件", "延误"],
    "refund": ["退款", "退钱", "退货", "取消订单", "未退款", "退款失败"],
    "quality": ["质量", "破损", "瑕疵", "假货", "过期", "损坏", "少件", "错发", "异味"],
    "service": ["态度", "服务", "客服", "语气", "推诿", "不耐烦", "无人处理"],
    "price": ["价格", "涨价", "优惠", "差价", "太贵", "标价"],
    "payment": ["支付", "扣款", "付款", "重复扣款", "账单", "到账"],
}

_CATEGORY_LABELS = {
    "logistics": "物流问题",
    "refund": "退款问题",
    "quality": "商品质量问题",
    "service": "服务态度问题",
    "price": "价格问题",
    "payment": "支付问题",
    "other": "其他问题",
}

_TICKET_STATUS_LABELS = {
    "open": "待处理",
    "assigned": "已分配",
    "in_progress": "处理中",
    "pending_customer": "待客户回复",
    "escalated": "已升级",
    "resolved": "已解决",
    "closed": "已关闭",
}

_CATEGORY_ALIASES = {
    "物流": "logistics",
    "物流问题": "logistics",
    "配送": "logistics",
    "退款": "refund",
    "退款问题": "refund",
    "售后": "refund",
    "质量": "quality",
    "质量问题": "quality",
    "商品质量": "quality",
    "商品质量问题": "quality",
    "服务": "service",
    "服务态度": "service",
    "服务态度问题": "service",
    "价格": "price",
    "价格问题": "price",
    "支付": "payment",
    "支付问题": "payment",
    "其他": "other",
    "其他问题": "other",
}

_NEGATIVE_WORDS = [
    "差", "垃圾", "愤怒", "失望", "投诉", "欺骗", "恶心", "气", "敷衍",
    "恶劣", "严重", "离谱", "无语", "太慢", "没人",
]
_POSITIVE_WORDS = ["感谢", "满意", "表扬", "很好", "不错", "点赞", "耐心"]
_URGENT_WORDS = ["起诉", "315", "曝光", "媒体", "律师", "人身", "威胁", "诈骗", "报警"]
_HIGH_WORDS = ["投诉", "严重", "多次", "一直", "无人", "丢件", "破损", "欺诈"]

_SUGGESTIONS: dict[str, list[str]] = {
    "logistics": [
        "联系承运商核实最新物流轨迹",
        "若超过 48 小时无更新，启动补发或退款流程",
        "主动向客户同步预计送达时间",
    ],
    "refund": [
        "核对订单支付与退款状态",
        "符合退款条件时优先原路退回",
        "若超时未到账，向客户提供退款流水号",
    ],
    "quality": [
        "请客户提供商品照片或视频作为凭证",
        "按售后政策提供换货、维修或补偿",
        "登记质量问题并反馈供应商追溯",
    ],
    "service": [
        "向客户致歉并复盘服务记录",
        "安排资深客服跟进处理",
        "必要时提供优惠券等补偿",
    ],
    "price": [
        "核对价格政策与优惠活动",
        "向客户说明差价规则",
        "可提供等值优惠券作为补偿",
    ],
    "payment": [
        "核对支付流水与账单",
        "重复扣款立即发起原路退款",
        "同步财务确认到账时间",
    ],
    "other": [
        "进一步了解客户具体诉求",
        "按升级流程转人工处理",
        "24 小时内回访客户",
    ],
}

_VALID_HANDLE_STATUS = ("pending", "processing", "resolved", "closed")


class ComplaintRepository(BaseRepository[Complaint]):
    """投诉数据访问。"""

    model = Complaint


class ComplaintService:
    """投诉业务逻辑。"""

    def __init__(self, db: Session) -> None:
        """初始化投诉服务。"""
        self.db = db
        self.repo = ComplaintRepository(db)

    # ------------------------------------------------------------------ 查询
    def list_complaints(
        self,
        *,
        page: int = 1,
        page_size: int = 10,
        status: str | None = None,
        complaint_type: str | None = None,
        severity: str | None = None,
        customer_id: int | None = None,
        user_id: int | None = None,
        keyword: str | None = None,
    ) -> tuple[Sequence[Complaint], int]:
        """分页查询投诉记录。"""
        conditions = []
        stmt = select(Complaint)
        count_stmt = select(func.count(Complaint.id))

        if status:
            conditions.append(Complaint.status == status)
        if complaint_type:
            conditions.append(Complaint.complaint_type == complaint_type)
        if severity:
            conditions.append(Complaint.severity == severity)
        if customer_id is not None:
            conditions.append(Complaint.customer_id == customer_id)
        if user_id is not None:
            stmt = stmt.join(Customer, Customer.id == Complaint.customer_id)
            count_stmt = count_stmt.join(Customer, Customer.id == Complaint.customer_id)
            conditions.append(Customer.account_user_id == user_id)
        if keyword:
            pattern = f"%{keyword.strip()}%"
            conditions.append(
                or_(
                    Complaint.complaint_no.ilike(pattern),
                    Complaint.complaint_content.ilike(pattern),
                )
            )

        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)
        total = self.db.execute(count_stmt).scalar_one()
        stmt = (
            stmt.order_by(Complaint.id.desc())
            .offset((max(page, 1) - 1) * page_size)
            .limit(page_size)
        )
        return self.db.execute(stmt).scalars().all(), total

    def get_complaint(self, complaint_id: int) -> Complaint:
        """按 ID 获取投诉记录。"""
        return self.repo.get_or_404(complaint_id, f"投诉不存在: {complaint_id}")

    def get_complaint_by_no(self, complaint_no: str) -> Complaint:
        """按投诉编号获取记录，供工具复用。"""
        complaint = self.db.execute(
            select(Complaint).where(Complaint.complaint_no == str(complaint_no))
        ).scalar_one_or_none()
        if complaint is None:
            raise NotFoundError(f"投诉不存在: {complaint_no}")
        return complaint

    def get_tracking(self, complaint_id: int) -> ComplaintTrackingOut:
        """返回投诉、关联工单、分配记录、处理日志与进度摘要。"""
        from app.schemas.complaint import ComplaintOut
        from app.services.ticket_service import TicketService

        complaint = self.get_complaint(complaint_id)
        ticket = None
        assignments: list[dict] = []
        logs = []
        if complaint.ticket_id is not None:
            ticket_service = TicketService(self.db)
            ticket = ticket_service.get_ticket(complaint.ticket_id)
            logs = ticket_service.get_logs(ticket.id)
            assignments = [
                {
                    "id": item.id,
                    "assigned_from": item.assigned_from,
                    "assigned_to": item.assigned_to,
                    "assigned_by": item.assigned_by,
                    "assign_reason": item.assign_reason,
                    "created_at": item.created_at,
                }
                for item in ticket_service.get_assignments(ticket.id)
            ]

        if ticket is not None:
            progress = {
                "status": ticket.status,
                "status_label": _TICKET_STATUS_LABELS.get(ticket.status, ticket.status),
                "assignee_id": ticket.assignee_id,
                "resolved_at": ticket.resolved_at,
                "closed_at": ticket.closed_at,
                "latest_note": logs[-1].operation_content if logs else None,
            }
        else:
            progress = {
                "status": complaint.status,
                "status_label": "未建单",
                "assignee_id": complaint.handler_id,
                "resolved_at": complaint.resolved_at,
                "closed_at": None,
                "latest_note": None,
            }

        return ComplaintTrackingOut(
            complaint=ComplaintOut.model_validate(complaint),
            ticket=TicketOut.model_validate(ticket) if ticket is not None else None,
            assignments=assignments,
            logs=[TicketLogOut.model_validate(log) for log in logs],
            progress=progress,
        )

    def generate_solution(self, complaint_id: int) -> ComplaintSolutionResponse:
        """生成处理方案：规则分析 + 知识库检索（失败时降级），不写库。"""
        complaint = self.get_complaint(complaint_id)
        result = self._analyze_text(complaint.complaint_content)

        knowledge_refs: list[dict] = []
        try:
            from app.schemas.knowledge import KnowledgeSearchRequest
            from app.services import knowledge_service

            search_result = knowledge_service.search(
                KnowledgeSearchRequest(query=complaint.complaint_content, top_k=3)
            )
            hits = (
                search_result.get("items")
                if isinstance(search_result, dict)
                else search_result
            )
            if isinstance(search_result, dict) and search_result.get("degraded"):
                hits = []
            for hit in hits or []:
                if not isinstance(hit, dict):
                    continue
                knowledge_refs.append(
                    {
                        "title": hit.get("title") or hit.get("document_name"),
                        "content": (hit.get("content") or hit.get("text") or "")[:200],
                        "score": hit.get("score"),
                    }
                )
        except Exception:  # pragma: no cover - 依赖 Milvus/知识库环境
            knowledge_refs = []

        suggestions = list(result["suggestions"])
        lines = [
            f"投诉编号：{complaint.complaint_no}",
            f"问题分类：{result['category_label']}（严重程度：{result['severity']}）",
            "处理建议：",
        ]
        lines.extend(
            f"{index}. {suggestion}" for index, suggestion in enumerate(suggestions, 1)
        )
        if knowledge_refs:
            lines.append("参考知识：")
            for ref in knowledge_refs:
                title = ref.get("title") or "未命名知识"
                lines.append(f"- {title}")

        return ComplaintSolutionResponse(
            complaint_id=complaint.id,
            complaint_no=complaint.complaint_no,
            solution="\n".join(lines),
            suggestions=suggestions,
            knowledge_refs=knowledge_refs,
            generated_at=datetime.now(timezone.utc),
        )

    # ------------------------------------------------------------------ 写入
    def create_complaint(
        self, payload: ComplaintCreate, actor: User | None = None
    ) -> Complaint:
        """创建投诉，自动生成投诉编号并做初步分类。

        customer 角色只能以自己的客户档案创建投诉，请求体中的 customer_id 会被覆盖。
        """
        customer_id = payload.customer_id
        if actor is not None:
            from app.services.customer_service import CustomerService

            roles = set(user_roles(actor))
            if Roles.CUSTOMER in roles and not (roles & set(Roles.STAFF)):
                own_id = CustomerService(self.db).get_customer_id_for_user(actor)
                if own_id is None:
                    raise ForbiddenError("账号未绑定客户资料，无法创建投诉")
                customer_id = own_id
        if customer_id is None:
            raise BusinessError("投诉必须关联客户")

        customer = self.db.get(Customer, customer_id)
        if customer is None:
            raise NotFoundError(f"客户不存在: {customer_id}")

        if payload.order_id is not None:
            order = self.db.get(Order, payload.order_id)
            if order is None:
                raise NotFoundError(f"订单不存在: {payload.order_id}")
            if order.customer_id != customer.id:
                raise BusinessError("订单不属于该客户")

        complaint_type = self._normalize_category(
            (payload.complaint_type or "").strip()
        ) or self._infer_category(payload.complaint_content)
        severity = (payload.severity or "").strip() or self._infer_severity(
            payload.complaint_content
        )

        complaint = Complaint(
            complaint_no=self._generate_complaint_no(),
            customer_id=customer.id,
            order_id=payload.order_id,
            complaint_type=complaint_type,
            complaint_content=payload.complaint_content,
            severity=severity,
            status=payload.status or "pending",
        )
        self.db.add(complaint)
        self.db.commit()
        self.db.refresh(complaint)
        return complaint

    def update_complaint(self, complaint_id: int, payload: ComplaintUpdate) -> Complaint:
        """更新投诉信息。"""
        complaint = self.get_complaint(complaint_id)
        data = payload.model_dump(exclude_unset=True)
        if data.get("complaint_type"):
            data["complaint_type"] = (
                self._normalize_category(str(data["complaint_type"])) or "other"
            )
        for key, value in data.items():
            if hasattr(complaint, key):
                setattr(complaint, key, value)
        self.db.commit()
        self.db.refresh(complaint)
        return complaint

    # ------------------------------------------------------------------ 分析
    def analyze(self, complaint_id: int) -> ComplaintAnalyzeResponse:
        """分析投诉原因：分类、情绪、严重程度与处理建议（不落库分析结果）。"""
        complaint = self.get_complaint(complaint_id)
        result = self._analyze_text(
            complaint.complaint_content, self._business_context(complaint)
        )

        complaint.complaint_type = result["category"]
        complaint.severity = result["severity"]
        if complaint.status == "pending":
            complaint.status = "processing"
        self.db.commit()
        self.db.refresh(complaint)

        return ComplaintAnalyzeResponse(
            complaint_id=complaint.id,
            complaint_no=complaint.complaint_no,
            complaint_type=result["category"],
            category_label=result["category_label"],
            sentiment=result["sentiment"],
            severity=result["severity"],
            suggestions=result["suggestions"],
            keywords=result["keywords"],
            summary=result["summary"],
            confidence=result["confidence"],
            llm_used=result["llm_used"],
            analyzed_at=datetime.now(timezone.utc),
        )

    def handle(
        self, complaint_id: int, payload: ComplaintHandleRequest, handler: User | None = None
    ) -> ComplaintHandleResponse:
        """处理投诉：写入 resolution 并更新状态。"""
        complaint = self.get_complaint(complaint_id)
        status = (payload.status or "resolved").strip()
        if status not in _VALID_HANDLE_STATUS:
            raise BusinessError(
                f"投诉状态不合法，可选: {', '.join(_VALID_HANDLE_STATUS)}"
            )

        complaint.resolution = payload.resolution
        complaint.status = status
        complaint.handler_id = payload.handler_id or (handler.id if handler else None)
        if status in ("resolved", "closed") and complaint.resolved_at is None:
            complaint.resolved_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(complaint)
        return ComplaintHandleResponse(
            complaint_id=complaint.id,
            complaint_no=complaint.complaint_no,
            status=complaint.status,
            resolution=complaint.resolution or "",
            message="投诉已处理",
        )

    # ------------------------------------------------------------------ 规则分析
    def _business_context(self, complaint: Complaint) -> list[str]:
        """汇总投诉关联订单/物流/退款状态，供分析与方案生成使用。"""
        if complaint.order_id is None:
            return []
        order = self.db.get(Order, complaint.order_id)
        if order is None:
            return []
        parts = [f"订单状态 {order.order_status}"]
        logistics = self.db.execute(
            select(Logistics).where(Logistics.order_id == order.id)
        ).scalar_one_or_none()
        if logistics is not None:
            parts.append(f"物流状态 {logistics.shipping_status}")
        refunds = list(
            self.db.execute(
                select(Refund).where(Refund.order_id == order.id).order_by(Refund.id)
            )
            .scalars()
            .all()
        )
        if refunds:
            parts.append(
                f"存在 {len(refunds)} 条退款申请（最近状态 {refunds[-1].refund_status}）"
            )
        return parts

    def _analyze_text(
        self, text: str, business_context: list[str] | None = None
    ) -> dict[str, Any]:
        """规则分析文本，必要时叠加 LLM 增强。"""
        content = (text or "").strip()
        category = self._infer_category(content)
        sentiment = self._infer_sentiment(content)
        severity = self._infer_severity(content)
        keywords = self._extract_keywords(content)
        suggestions = list(_SUGGESTIONS.get(category, _SUGGESTIONS["other"]))
        confidence = 0.7
        llm_used = False

        if severity == "urgent" and "升级为紧急工单并通知主管" not in suggestions:
            suggestions.insert(0, "升级为紧急工单并通知主管")
        if category != "other":
            confidence += 0.1
        if severity in ("high", "urgent"):
            confidence += 0.05

        llm_result = self._try_llm_analyze(content, business_context)
        if llm_result:
            llm_used = True
            llm_category = llm_result.get("category")
            if isinstance(llm_category, str):
                normalized = self._normalize_category(llm_category.strip())
                if normalized:
                    category = normalized
                    suggestions = list(_SUGGESTIONS.get(category, suggestions))
            llm_sentiment = llm_result.get("sentiment")
            if isinstance(llm_sentiment, str) and llm_sentiment in (
                "positive",
                "neutral",
                "negative",
            ):
                sentiment = llm_sentiment
            llm_severity = llm_result.get("severity")
            if isinstance(llm_severity, str) and llm_severity in (
                "low",
                "normal",
                "high",
                "urgent",
            ):
                severity = llm_severity
            for item in llm_result.get("suggestions") or []:
                if isinstance(item, str) and item.strip() and item.strip() not in suggestions:
                    suggestions.append(item.strip())
            confidence = max(confidence, 0.85)

        summary = content[:60] + ("..." if len(content) > 60 else "")
        if business_context:
            context_text = "；".join(business_context)
            summary = f"业务上下文：{context_text}。{summary}"
            suggestions.insert(0, f"业务上下文：{context_text}")
        return {
            "category": category,
            "category_label": _CATEGORY_LABELS.get(category, _CATEGORY_LABELS["other"]),
            "sentiment": sentiment,
            "severity": severity,
            "suggestions": suggestions[:6],
            "keywords": keywords,
            "summary": summary,
            "confidence": round(min(confidence, 0.98), 2),
            "llm_used": llm_used,
        }

    def _infer_category(self, text: str) -> str:
        scores: dict[str, int] = {}
        for category, words in _CATEGORY_KEYWORDS.items():
            score = sum(1 for word in words if word in text)
            if score:
                scores[category] = score
        if not scores:
            return "other"
        return max(scores, key=scores.get)

    def _normalize_category(self, category: str) -> str:
        if not category:
            return ""
        if category in _CATEGORY_LABELS:
            return category
        return _CATEGORY_ALIASES.get(category, "")

    def _infer_sentiment(self, text: str) -> str:
        negative = sum(1 for word in _NEGATIVE_WORDS if word in text)
        positive = sum(1 for word in _POSITIVE_WORDS if word in text)
        if positive > 0 and negative == 0:
            return "positive"
        if negative > 0:
            return "negative"
        return "neutral"

    def _infer_severity(self, text: str) -> str:
        if any(word in text for word in _URGENT_WORDS):
            return "urgent"
        if sum(1 for word in _HIGH_WORDS if word in text) >= 1:
            return "high"
        if len(text) >= 120:
            return "high"
        if len(text) < 15:
            return "low"
        return "normal"

    def _extract_keywords(self, text: str) -> list[str]:
        hits: list[str] = []
        for words in _CATEGORY_KEYWORDS.values():
            for word in words:
                if word in text and word not in hits:
                    hits.append(word)
        for word in _URGENT_WORDS + _HIGH_WORDS:
            if word in text and word not in hits:
                hits.append(word)
        return hits[:10]

    def _try_llm_analyze(
        self, text: str, business_context: list[str] | None = None
    ) -> dict[str, Any]:
        """可选 LLM 分析；任何异常都静默降级为规则结果。"""
        try:
            from app.core.config import settings

            if settings.llm_provider == "mock":
                return {}
            from app.llm.llm_manager import llm_manager

            if not llm_manager.is_available():
                return {}
            user_content = text[:1000]
            if business_context:
                user_content += f"\n业务上下文：{'；'.join(business_context)}"
            result = llm_manager.chat_json(
                [
                    {
                        "role": "system",
                        "content": (
                            "你是客服投诉分析助手。请输出 JSON："
                            '{"category":"logistics|refund|quality|service|price|payment|other",'
                            '"sentiment":"positive|neutral|negative",'
                            '"severity":"low|normal|high|urgent",'
                            '"suggestions":["中文建议"]}'
                        ),
                    },
                    {"role": "user", "content": user_content},
                ],
                temperature=0.1,
            )
            return result if isinstance(result, dict) else {}
        except Exception:  # pragma: no cover - 依赖外部 LLM
            return {}

    # ------------------------------------------------------------------ 内部
    def _generate_complaint_no(self) -> str:
        """生成投诉编号：CP + 时间戳 + 随机后缀。"""
        now = datetime.now(timezone.utc)
        for _ in range(5):
            candidate = f"CP{now:%Y%m%d%H%M%S}{random.randint(0, 999):03d}"
            if self.repo.get_by(complaint_no=candidate) is None:
                return candidate
        return f"CP{now:%Y%m%d%H%M%S}{uuid.uuid4().hex[:6].upper()}"
