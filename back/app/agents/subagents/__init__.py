"""专业子 Agent 包：定义 ``BaseSubAgent`` 抽象基类、注册表与工具执行辅助。

每个子 Agent 负责一个业务域，``handle`` 接收客户原话与上下文，
内部调用 1~3 个业务工具并把结果汇总为契约结构::

    {"agent": str, "summary": str, "tool_calls": [tool_result...], "data": dict}

核心功能：
1. 提供 BaseSubAgent 抽象基类：关键词路由匹配、工具执行（含权限与数据隔离、
   只读结果缓存、写操作保护）以及单号/手机号/邮箱/地址等提取辅助。
2. 集中定义常见业务单号正则与状态中文名映射。
3. 在注册表中注册全部专业子 Agent，并提供按名称查询与列表能力。

核心流程：
1. 业务域路由与提取（BaseSubAgent.match_score / matches / order_no 等）
匹配意图与解析参数
按关键词命中长度计算匹配得分，并用正则或上下文提取订单号、工单号、退款单号、运单号、手机号、邮箱和地址。

2. 工具执行与数据隔离（BaseSubAgent.execute_tool）
安全调用单个工具
校验工具是否在允许列表内，按角色注入 customer_id 数据隔离，只读工具命中缓存直接返回，否则经 tool_manager 执行并缓存成功结果。

3. 批量工具调用与事件推送（BaseSubAgent.run_tools）
按计划执行多个工具
过滤计划步骤未声明的写操作，按 limit 依次执行工具，并推送 tool_call/tool_result 事件。

4. 结果汇总（BaseSubAgent.build_response / first_data / merged_data）
构造契约返回结构
从工具结果中提取首条成功数据或合并全部 data，附加中文摘要，生成包含 agent、summary、tool_calls、data 的响应。

5. 子 Agent 注册（register_subagent / get_subagent / list_subagents）
管理内置子 Agent
导入六个业务子 Agent 并实例化注册到 SUBAGENTS，支持按名称查询与列表展示能力描述。
"""

from __future__ import annotations

import copy
import json
import logging
import re
from abc import ABC, abstractmethod
from typing import Any, Callable

from app.core.constants import Roles
from app.harness.tool_manager.tool_manager import tool_manager

logger = logging.getLogger(__name__)

# 常见业务单号正则
# 订单号正则（SO/ORD 前缀）
ORDER_NO_RE = re.compile(r"(SO\d{8,}|ORD\d{6,})", re.IGNORECASE)
# 工单号正则（TK 前缀）
TICKET_NO_RE = re.compile(r"(TK\d{8,})", re.IGNORECASE)
# 退款单号正则（RF 前缀）
REFUND_NO_RE = re.compile(r"(RF\d{8,})", re.IGNORECASE)
# 运单号正则（常见快递公司前缀）
TRACKING_NO_RE = re.compile(
    r"\b((?:SF|YT|JD|ZTO|STO|YTO|EMS|DBL)\d{8,})\b", re.IGNORECASE
)
# 中国大陆手机号正则
PHONE_RE = re.compile(r"\b(1[3-9]\d{9})\b")
# 邮箱地址正则
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")

# 状态码到中文名称的映射
STATUS_LABELS: dict[str, str] = {
    "pending_payment": "待支付",
    "paid": "已支付待发货",
    "shipped": "已发货",
    "delivered": "已签收",
    "completed": "已完成",
    "cancelled": "已取消",
    "refunding": "退款中",
    "refunded": "已退款",
    "in_transit": "运输中",
    "delayed": "延迟",
    "exception": "异常",
    "pending": "待揽收",
    "open": "待处理",
    "assigned": "已分配",
    "in_progress": "处理中",
    "pending_customer": "待客户回复",
    "resolved": "已解决",
    "closed": "已关闭",
    "approved": "审核通过",
    "processing": "处理中",
    "succeeded": "退款成功",
    "rejected": "已驳回",
    "failed": "失败",
    # 会员等级
    "normal": "普通会员",
    "silver": "白银会员",
    "gold": "黄金会员",
    "platinum": "铂金会员",
}


# 子 Agent 抽象基类
class BaseSubAgent(ABC):
    """子 Agent 抽象基类。"""

    # 子 Agent 名称（用于路由与注册）
    name: str = "base"
    # 子 Agent 能力描述
    description: str = ""
    # 业务域关键词列表（用于匹配客户问题）
    keywords: list[str] = []
    # 该子 Agent 可调用的工具名称列表
    tools: list[str] = []

    # 写操作工具：只有计划步骤显式声明时才允许执行
    WRITE_TOOLS = frozenset(
        {
            "modify_order",
            "cancel_order",
            "create_refund",
            "report_logistics_issue",
            "create_ticket",
            "assign_ticket",
            "update_ticket",
            "close_ticket",
            "update_customer_info",
        }
    )

    # ------------------------------------------------------------------ 路由
    # 计算关键词匹配得分（命中词长度之和）
    def match_score(self, query: str) -> int:
        """关键词匹配得分（命中词长度之和）。"""
        text = query or ""
        return sum(len(word) for word in self.keywords if word in text)

    # 判断问题是否匹配该子 Agent 业务域
    def matches(self, query: str) -> bool:
        """是否匹配该子 Agent 的业务域。"""
        return self.match_score(query) > 0

    # ------------------------------------------------------------------ 执行
    # 处理客户请求（子类实现）
    @abstractmethod
    async def handle(self, query: str, context: dict[str, Any]) -> dict[str, Any]:
        """处理客户请求，返回契约结构。"""
        raise NotImplementedError

    # -- 工具调用 ---------------------------------------------------------
    # 执行单个工具（含权限、客户数据隔离与只读缓存）
    def execute_tool(
        self, name: str, arguments: dict[str, Any] | None, context: dict[str, Any]
    ) -> dict[str, Any]:
        """执行单个工具（异常转换为标准失败结果）。

        同一次任务内对相同参数的只读工具做结果缓存，避免多个步骤重复查询；
        写操作永不缓存，保证状态变更真实生效。
        """
        # 过滤掉多余的空参数
        clean = {
            key: value
            for key, value in (arguments or {}).items()
            if value is not None and value != ""
        }
        # 校验工具是否在当前 Agent 配置允许范围内
        allowed_tools = context.get("allowed_tools")
        if allowed_tools is None:
            allowed_tools = (context.get("agent_config") or {}).get("tools")
        if allowed_tools and name not in set(allowed_tools):
            return {
                "tool": name,
                "success": False,
                "data": None,
                "error": f"工具 {name} 不在当前 Agent 配置允许范围内",
                "duration_ms": 0.0,
            }
        role = str(context.get("role") or Roles.CUSTOMER)
        # 数据隔离：工具声明了 customer_id 时，把当前会话的客户范围注入参数；
        # customer 角色强制使用自己的 customer_id，staff 仅在未显式提供时补全。
        context_customer_id = context.get("customer_id")
        if role == Roles.CUSTOMER and context_customer_id is None:
            # 未绑定客户资料的客户账号不允许访问业务数据，避免绕过归属校验。
            if name not in {"search_faq", "search_customer_policy"}:
                return {
                    "tool": name,
                    "success": False,
                    "data": None,
                    "error": "当前账号未绑定客户资料，暂时无法查询业务数据，请联系客服绑定。",
                    "duration_ms": 0.0,
                }
        if context_customer_id is not None:
            try:
                # 查询工具参数定义，若声明了 customer_id 则注入会话客户范围
                spec = tool_manager.get(name)
                properties = (getattr(spec, "parameters", None) or {}).get(
                    "properties"
                ) or {}
                if "customer_id" in properties:
                    if role == Roles.CUSTOMER or "customer_id" not in clean:
                        clean["customer_id"] = context_customer_id
            except Exception:
                pass
        # 只读工具尝试命中本任务内的结果缓存
        cache = context.get("tool_cache")
        cache_key = None
        if isinstance(cache, dict) and name not in self.WRITE_TOOLS:
            cache_key = self._cache_key(name, clean)
            cached = cache.get(cache_key)
            if cached is not None:
                result = copy.deepcopy(cached)
                result["_cached"] = True
                return result
        try:
            # 通过工具管理器统一执行（内部处理权限与审计）
            result = tool_manager.execute(
                name,
                clean,
                role=role,
                actor=context.get("actor") or context.get("session_id"),
                run_id=context.get("run_id") or context.get("task_no"),
            )
        except Exception as exc:  # pragma: no cover - 工具管理器本身已兜底
            logger.warning("子 Agent %s 调用工具失败(%s): %s", self.name, name, exc)
            result = {
                "tool": name,
                "success": False,
                "data": None,
                "error": str(exc),
                "duration_ms": 0.0,
            }
        # 成功结果写入缓存（写操作不缓存）
        if cache_key is not None and result.get("success"):
            cache[cache_key] = copy.deepcopy(result)
        return result

    # 生成只读工具缓存键
    @staticmethod
    def _cache_key(name: str, arguments: dict[str, Any]) -> str:
        """只读工具缓存键：工具名 + 排序后的参数 JSON。"""
        return f"{name}:{json.dumps(arguments, ensure_ascii=False, sort_keys=True, default=str)}"

    # 批量执行工具并推送 tool_call / tool_result 事件
    def run_tools(
        self,
        calls: list[tuple[str, dict[str, Any]]],
        context: dict[str, Any],
        *,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        """批量执行工具（最多 ``limit`` 个），并推送 tool_call/tool_result 事件。

        若执行器在上下文中传入 ``step_tools``（当前计划步骤声明的工具），
        则写操作必须属于该步骤，防止子 Agent 在“查询步骤”里误执行写操作。
        """
        results: list[dict[str, Any]] = []
        emit = context.get("emit")
        step_tools = [str(item) for item in (context.get("step_tools") or [])]
        filtered: list[tuple[str, dict[str, Any]]] = []
        # 过滤掉计划步骤未声明的写操作
        for name, arguments in calls:
            if step_tools and name in self.WRITE_TOOLS and name not in step_tools:
                logger.info(
                    "子 Agent %s 跳过计划外的写操作 %s（本步骤工具：%s）",
                    self.name,
                    name,
                    step_tools,
                )
                continue
            filtered.append((name, arguments))
        # 按数量上限依次执行工具并推送事件
        for name, arguments in filtered[:limit]:
            clean = {
                key: value
                for key, value in (arguments or {}).items()
                if value is not None and value != ""
            }
            result = self.execute_tool(name, clean, context)
            # 缓存命中的结果直接返回，不重复推送事件
            if result.pop("_cached", False):
                result["cached"] = True
                results.append(result)
                continue
            self._emit(
                emit,
                "tool_call",
                {"agent": self.name, "tool": name, "arguments": clean},
            )
            self._emit(
                emit,
                "tool_result",
                {
                    "agent": self.name,
                    "tool": name,
                    "success": bool(result.get("success")),
                    "data": result.get("data"),
                    "error": result.get("error"),
                    "duration_ms": result.get("duration_ms", 0.0),
                },
            )
            results.append(result)
        return results

    # ------------------------------------------------------------------ 取值
    # 提取订单号（优先从 query 正则匹配，其次读上下文）
    def order_no(self, query: str, context: dict[str, Any]) -> str | None:
        """从 query / context 提取订单号。"""
        match = ORDER_NO_RE.search(query or "")
        if match:
            return match.group(1).upper()
        value = context.get("order_no")
        return str(value) if value else None

    # 提取工单号
    def ticket_no(self, query: str, context: dict[str, Any]) -> str | None:
        """从 query / context 提取工单号。"""
        match = TICKET_NO_RE.search(query or "")
        if match:
            return match.group(1).upper()
        value = context.get("ticket_no")
        return str(value) if value else None

    # 提取退款单号
    def refund_no(self, query: str, context: dict[str, Any]) -> str | None:
        """从 query / context 提取退款单号。"""
        match = REFUND_NO_RE.search(query or "")
        if match:
            return match.group(1).upper()
        value = context.get("refund_no")
        return str(value) if value else None

    # 提取运单号
    def tracking_no(self, query: str, context: dict[str, Any]) -> str | None:
        """从 query / context 提取运单号。"""
        match = TRACKING_NO_RE.search(query or "")
        if match:
            return match.group(1).upper()
        value = context.get("tracking_no")
        return str(value) if value else None

    # 从上下文读取客户 ID
    @staticmethod
    def customer_id(context: dict[str, Any]) -> int | None:
        """从上下文读取客户 ID。"""
        value = context.get("customer_id")
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    # 判断文本是否包含任一关键词
    @staticmethod
    def wants(query: str, *words: str) -> bool:
        """判断 query 是否包含任一关键词。"""
        return any(word in (query or "") for word in words)

    # 从文本中提取手机号
    @staticmethod
    def extract_phone(query: str) -> str | None:
        """提取手机号。"""
        match = PHONE_RE.search(query or "")
        return match.group(1) if match else None

    # 从文本中提取邮箱
    @staticmethod
    def extract_email(query: str) -> str | None:
        """提取邮箱。"""
        match = EMAIL_RE.search(query or "")
        return match.group(0) if match else None

    # 从“地址改成 xxx / 寄到 xxx”中提取新地址
    @staticmethod
    def extract_address(query: str) -> str | None:
        """从“地址改成 xxx / 寄到 xxx”中提取新地址。"""
        match = re.search(
            r"(?:地址|寄到|送到|改到|收货地址)[^，。;；\n]{0,4}(?:是|为|改成|改为|：|:)?\s*"
            r"([\u4e00-\u9fffA-Za-z0-9省市区县路街道号栋单元室\-\s]{6,60})",
            query or "",
        )
        if match:
            return match.group(1).strip()
        return None

    # ------------------------------------------------------------------ 汇总
    # 状态码转中文名
    @staticmethod
    def status_label(status: str | None) -> str:
        """状态中文名。"""
        return STATUS_LABELS.get(str(status or ""), str(status or "未知"))

    # 筛选成功的工具结果
    @staticmethod
    def successful(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """筛选成功的工具结果。"""
        return [item for item in results if item.get("success")]

    # 取指定工具第一个成功结果的数据
    def first_data(self, results: list[dict[str, Any]], tool: str) -> dict[str, Any]:
        """取指定工具第一个成功结果的数据。"""
        for item in results:
            if item.get("tool") == tool and item.get("success") and isinstance(item.get("data"), dict):
                return item["data"]
        return {}

    # 合并所有成功结果的数据
    def merged_data(self, results: list[dict[str, Any]]) -> dict[str, Any]:
        """合并所有成功结果的数据。"""
        merged: dict[str, Any] = {}
        for item in self.successful(results):
            data = item.get("data")
            if isinstance(data, dict):
                merged.update(data)
        return merged

    # 汇总所有失败工具的原因
    @staticmethod
    def errors_text(results: list[dict[str, Any]]) -> str:
        """汇总失败原因。"""
        errors = [
            f"{item.get('tool')}: {item.get('error')}"
            for item in results
            if not item.get("success")
        ]
        return "；".join(errors)

    # 构造契约要求的返回结构
    def build_response(
        self, summary: str, results: list[dict[str, Any]], data: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """构造契约要求的返回结构。"""
        return {
            "agent": self.name,
            "summary": summary,
            "tool_calls": results,
            "data": data if data is not None else self.merged_data(results),
        }

    # 安全推送事件（回调异常时仅记录日志）
    @staticmethod
    def _emit(
        emit: Callable[[str, dict[str, Any]], None] | None,
        event_type: str,
        data: dict[str, Any],
    ) -> None:
        if not callable(emit):
            return
        try:
            emit(event_type, data)
        except Exception as exc:  # pragma: no cover
            logger.debug("子 Agent 事件推送失败: %s", exc)


# ---------------------------------------------------------------------------
# 注册表
# ---------------------------------------------------------------------------

# 已注册子 Agent 映射：名称 -> 子 Agent 实例
SUBAGENTS: dict[str, BaseSubAgent] = {}


# 注册子 Agent 到全局注册表
def register_subagent(agent: BaseSubAgent) -> BaseSubAgent:
    """注册子 Agent。"""
    SUBAGENTS[agent.name] = agent
    return agent


# 按名称获取子 Agent
def get_subagent(name: str) -> BaseSubAgent | None:
    """按名称获取子 Agent。"""
    return SUBAGENTS.get(str(name or ""))


# 列出全部子 Agent 的能力描述
def list_subagents() -> list[dict[str, Any]]:
    """列出全部子 Agent 的能力描述。"""
    return [
        {
            "name": agent.name,
            "description": agent.description,
            "keywords": list(agent.keywords),
            "tools": list(agent.tools),
        }
        for agent in SUBAGENTS.values()
    ]


# 导入各业务子 Agent 并自动注册
from app.agents.subagents.account_agent import AccountAgent  # noqa: E402
from app.agents.subagents.knowledge_agent import KnowledgeAgent  # noqa: E402
from app.agents.subagents.logistics_agent import LogisticsAgent  # noqa: E402
from app.agents.subagents.order_agent import OrderAgent  # noqa: E402
from app.agents.subagents.payment_agent import PaymentAgent  # noqa: E402
from app.agents.subagents.ticket_agent import TicketAgent  # noqa: E402

# 实例化并注册全部内置子 Agent
for _cls in (OrderAgent, PaymentAgent, LogisticsAgent, TicketAgent, KnowledgeAgent, AccountAgent):
    register_subagent(_cls())

# 模块导出列表
__all__ = [
    "BaseSubAgent",
    "SUBAGENTS",
    "register_subagent",
    "get_subagent",
    "list_subagents",
    "OrderAgent",
    "PaymentAgent",
    "LogisticsAgent",
    "TicketAgent",
    "KnowledgeAgent",
    "AccountAgent",
    "STATUS_LABELS",
]
