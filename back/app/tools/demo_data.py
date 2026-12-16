"""业务演示数据与轻量序列化辅助模块。

职责与核心功能：
1. 演示数据：提供一套完整的客户 / 订单 / 支付 / 物流 / 退款 / 投诉 / 工单 / 政策 / FAQ 演示数据，
   使系统在**没有数据库**的情况下也能完整演示智能客服对话；
2. 序列化：提供 ORM 对象到 dict 的序列化函数，保证所有业务工具只返回可 JSON 序列化的 dict；
3. 数据查找：提供演示数据的查找函数，工具在数据库异常或查不到记录时回退到这里；
4. 业务辅助：提供时间线拼装、物流异常分析、单号生成与关键词检索等轻量工具函数。

注意：本模块只使用标准库，不依赖数据库连接，导入安全。

核心流程：
1. 演示数据定义（CUSTOMERS / ORDERS / PAYMENTS / LOGISTICS / REFUNDS / COMPLAINTS / TICKETS / POLICIES / FAQS）
内置全量演示数据集
在模块级提供客户、会员、订单、支付、物流、退款、投诉、工单、政策与 FAQ 示例数据。
时间字段由 _days_ago / now / iso 生成，金额由 money 规范化为 float。

2. 演示数据开关校验（demo_allowed / ensure_demo_allowed）
控制回退边界
读取配置 allow_demo_data 与 app_env，生产环境强制关闭演示回退。
关闭时 ensure_demo_allowed 抛出 NotFoundError，禁止虚构业务数据。

3. ORM 序列化（customer_to_dict / membership_to_dict / order_to_dict / complaint_to_dict 等）
统一输出规范字段
通过 _field 兼容 ORM 对象与演示 dict 两种字段来源。
将各类业务对象转为 JSON 兼容 dict，并支持 build_order_timeline 拼装时间线。

4. 演示数据查找与检索（find_customer / find_order / find_logistics / find_complaint / search_policies / search_faqs）
工具层回退查询
各 find_* 函数按单号、客户ID或关键词查找演示记录并做归属校验，返回深拷贝。
search_policies / search_faqs 通过 _tokens 与 _overlap 计算关键词重合度排序返回。

5. 业务辅助（analyze_logistics_abnormal / demo_order_detail / demo_logistics_detail / next_serial）
供工具与子 Agent 复用
analyze_logistics_abnormal 结合状态与事件时间判断物流异常并给出建议。
demo_*_detail 组装完整详情，next_serial 生成当日流水单号。
"""

from __future__ import annotations

import copy
import re
from datetime import datetime, timedelta, timezone
from typing import Any

# ---------------------------------------------------------------------------
# 基础工具函数
# ---------------------------------------------------------------------------


# 获取当前时间
def now() -> datetime:
    """当前 UTC 时间，统一使用带时区的 UTC，避免跨时区比较出错。"""
    return datetime.now(timezone.utc)


# 时间转 ISO 字符串
def iso(value: datetime | str | None) -> str | None:
    """把 datetime 转成 ISO 字符串（None 原样返回）；无时区的时间按 UTC 处理。"""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


# 金额规范化
def money(value: Any) -> float:
    """金额统一转 float 并保留两位小数，避免 Decimal 无法 JSON 序列化。"""
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


# 判断是否允许使用演示数据
def demo_allowed() -> bool:
    """演示数据回退是否允许：需显式开启且非生产环境。"""
    try:
        from app.core.config import settings

        # 生产环境强制关闭演示回退，防止虚构业务数据
        return bool(settings.allow_demo_data) and settings.app_env != "production"
    except Exception:  # pragma: no cover - 配置不可用时安全关闭
        return False


# 校验演示数据回退权限
def ensure_demo_allowed(subject: Any = None) -> None:
    """演示回退关闭时抛出明确的“数据不存在”失败，禁止虚构数据。"""
    if demo_allowed():
        return
    from app.core.exceptions import NotFoundError

    label = str(subject).strip() if subject is not None else ""
    raise NotFoundError(f"数据不存在: {label or '未找到匹配记录'}")


# 计算 N 天前的时间
def _days_ago(days: int, hours: int = 0) -> datetime:
    """返回当前时间往前推指定天数、小时数后的 UTC 时间，用于构造演示时间。"""
    return now() - timedelta(days=days, hours=hours)


# 解析 ISO 时间字符串
def _dt(text: str) -> datetime:
    """把 ISO 格式的时间字符串解析为 datetime 对象。"""
    return datetime.fromisoformat(text)


# ---------------------------------------------------------------------------
# 演示数据：客户 / 会员
# ---------------------------------------------------------------------------

# 演示客户数据（包含客户画像与会员等级字段）
CUSTOMERS: list[dict[str, Any]] = [
    {
        "id": 1,
        "customer_no": "CU20260001",
        "name": "张伟",
        "phone": "13800001111",
        "email": "zhangwei@example.com",
        "gender": "male",
        "member_level": "gold",
        "points": 3280,
        "total_spent": 12680.50,
        "tags": ["高价值客户", "数码爱好者", "偏好顺丰"],
        "remark": "老客户，历史投诉 0 次，对物流时效敏感。",
        "last_contact_at": _days_ago(0, 2),
    },
    {
        "id": 2,
        "customer_no": "CU20260002",
        "name": "李娜",
        "phone": "13900002222",
        "email": "lina@example.com",
        "gender": "female",
        "member_level": "silver",
        "points": 860,
        "total_spent": 3560.00,
        "tags": ["新客", "价格敏感"],
        "remark": "注册 3 个月，首次购买智能手表。",
        "last_contact_at": _days_ago(1),
    },
    {
        "id": 3,
        "customer_no": "CU20260003",
        "name": "王强",
        "phone": "13700003333",
        "email": "wangqiang@example.com",
        "gender": "male",
        "member_level": "normal",
        "points": 120,
        "total_spent": 199.00,
        "tags": ["普通会员"],
        "remark": "仅购买过保温杯一次。",
        "last_contact_at": _days_ago(30),
    },
]

# 演示会员等级权益配置（normal / silver / gold / platinum）
MEMBERSHIPS: dict[str, dict[str, Any]] = {
    "normal": {
        "level": "normal",
        "label": "普通会员",
        "discount": 1.0,
        "free_shipping_threshold": 199.0,
        "points_rate": 1.0,
        "benefits": ["积分抵现", "生日优惠券"],
        "next_level": "silver",
        "upgrade_hint": "累计消费满 2000 元升级为白银会员",
    },
    "silver": {
        "level": "silver",
        "label": "白银会员",
        "discount": 0.98,
        "free_shipping_threshold": 99.0,
        "points_rate": 1.2,
        "benefits": ["98 折会员价", "满 99 包邮", "生日双倍积分", "7 天无理由退货"],
        "next_level": "gold",
        "upgrade_hint": "累计消费满 10000 元升级为黄金会员",
    },
    "gold": {
        "level": "gold",
        "label": "黄金会员",
        "discount": 0.95,
        "free_shipping_threshold": 0.0,
        "points_rate": 1.5,
        "benefits": [
            "95 折会员价",
            "全场包邮",
            "专属客服通道",
            "退货免运费",
            "生日礼包",
            "优先发货",
        ],
        "next_level": "platinum",
        "upgrade_hint": "累计消费满 30000 元升级为铂金会员",
    },
    "platinum": {
        "level": "platinum",
        "label": "铂金会员",
        "discount": 0.9,
        "free_shipping_threshold": 0.0,
        "points_rate": 2.0,
        "benefits": ["9 折会员价", "专属客户经理", "极速退款", "免费上门取件", "优先客服"],
        "next_level": None,
        "upgrade_hint": "已是最高等级会员",
    },
}

# ---------------------------------------------------------------------------
# 演示数据：订单 / 支付 / 物流
# ---------------------------------------------------------------------------

# 演示订单数据
ORDERS: list[dict[str, Any]] = [
    {
        "id": 1001,
        "order_no": "SO202611280001",
        "customer_id": 1,
        "status": "shipped",
        "total_amount": 899.00,
        "discount_amount": 44.95,
        "payable_amount": 854.05,
        "currency": "CNY",
        "payment_method": "alipay",
        "receiver_name": "张伟",
        "receiver_phone": "13800001111",
        "shipping_address": {
            "province": "上海市",
            "city": "上海市",
            "district": "浦东新区",
            "detail": "世纪大道 100 号 8 栋 1201 室",
        },
        "items": [
            {
                "sku": "SKU-1001",
                "name": "智能降噪耳机 Pro",
                "quantity": 1,
                "price": 899.00,
                "spec": "曜石黑",
            }
        ],
        "remark": "请放门卫，勿放快递柜。",
        "placed_at": _days_ago(4),
    },
    {
        "id": 1002,
        "order_no": "SO202611290002",
        "customer_id": 1,
        "status": "delivered",
        "total_amount": 299.00,
        "discount_amount": 0.00,
        "payable_amount": 299.00,
        "currency": "CNY",
        "payment_method": "wechat",
        "receiver_name": "张伟",
        "receiver_phone": "13800001111",
        "shipping_address": {
            "province": "浙江省",
            "city": "杭州市",
            "district": "西湖区",
            "detail": "文三路 478 号 A 座 902",
        },
        "items": [
            {
                "sku": "SKU-2002",
                "name": "运动手环 5 代",
                "quantity": 1,
                "price": 299.00,
                "spec": "午夜蓝",
            }
        ],
        "remark": "",
        "placed_at": _days_ago(5),
    },
    {
        "id": 1003,
        "order_no": "SO202612010003",
        "customer_id": 2,
        "status": "paid",
        "total_amount": 1599.00,
        "discount_amount": 31.98,
        "payable_amount": 1567.02,
        "currency": "CNY",
        "payment_method": "alipay",
        "receiver_name": "李娜",
        "receiver_phone": "13900002222",
        "shipping_address": {
            "province": "北京市",
            "city": "北京市",
            "district": "朝阳区",
            "detail": "望京 SOHO T3 座 2201",
        },
        "items": [
            {
                "sku": "SKU-3003",
                "name": "智能手表 GT5",
                "quantity": 1,
                "price": 1599.00,
                "spec": "星光银",
            }
        ],
        "remark": "工作日送货，提前电话联系。",
        "placed_at": _days_ago(1),
    },
    {
        "id": 1004,
        "order_no": "SO202610150004",
        "customer_id": 3,
        "status": "completed",
        "total_amount": 199.00,
        "discount_amount": 0.00,
        "payable_amount": 199.00,
        "currency": "CNY",
        "payment_method": "wechat",
        "receiver_name": "王强",
        "receiver_phone": "13700003333",
        "shipping_address": {
            "province": "广东省",
            "city": "深圳市",
            "district": "南山区",
            "detail": "科技园南路 18 号 3 栋 501",
        },
        "items": [
            {
                "sku": "SKU-4004",
                "name": "真空保温杯 500ml",
                "quantity": 1,
                "price": 199.00,
                "spec": "钛金灰",
            }
        ],
        "remark": "",
        "placed_at": _days_ago(48),
    },
]

# 演示支付数据
PAYMENTS: list[dict[str, Any]] = [
    {
        "id": 1,
        "payment_no": "PAY20261128000101",
        "order_id": 1001,
        "order_no": "SO202611280001",
        "amount": 854.05,
        "method": "alipay",
        "status": "succeeded",
        "transaction_id": "2026112822001440071234567890",
        "paid_at": _days_ago(4),
    },
    {
        "id": 2,
        "payment_no": "PAY20261129000201",
        "order_id": 1002,
        "order_no": "SO202611290002",
        "amount": 299.00,
        "method": "wechat",
        "status": "succeeded",
        "transaction_id": "4200001887202611291234567890",
        "paid_at": _days_ago(5),
    },
    {
        "id": 3,
        "payment_no": "PAY20261201000301",
        "order_id": 1003,
        "order_no": "SO202612010003",
        "amount": 1567.02,
        "method": "alipay",
        "status": "succeeded",
        "transaction_id": "2026120122001440079876543210",
        "paid_at": _days_ago(1),
    },
    {
        "id": 4,
        "payment_no": "PAY20261015000401",
        "order_id": 1004,
        "order_no": "SO202610150004",
        "amount": 199.00,
        "method": "wechat",
        "status": "succeeded",
        "transaction_id": "4200001887202610151234567890",
        "paid_at": _days_ago(48),
    },
]

# 演示物流数据（含物流轨迹事件）
LOGISTICS: list[dict[str, Any]] = [
    {
        "id": 1,
        "tracking_no": "SF1234567890123",
        "order_id": 1001,
        "order_no": "SO202611280001",
        "carrier": "顺丰速运",
        "carrier_phone": "95338",
        "status": "in_transit",
        "current_location": "杭州转运中心",
        "is_abnormal": False,
        "estimated_delivery_at": _days_ago(0, -6),
        "delivered_at": None,
        "events": [
            {"time": iso(_days_ago(4)), "location": "上海市", "description": "快件已揽收"},
            {"time": iso(_days_ago(3)), "location": "上海转运中心", "description": "快件已发出"},
            {"time": iso(_days_ago(1, 6)), "location": "杭州转运中心", "description": "快件已到达杭州转运中心"},
            {"time": iso(_days_ago(0, 8)), "location": "杭州西湖营业点", "description": "快件正在派送中，请保持电话畅通"},
        ],
    },
    {
        "id": 2,
        "tracking_no": "YT9876543210987",
        "order_id": 1002,
        "order_no": "SO202611290002",
        "carrier": "圆通速递",
        "carrier_phone": "95554",
        "status": "delayed",
        "current_location": "杭州西湖网点",
        "is_abnormal": True,
        "estimated_delivery_at": _days_ago(0, -24),
        "delivered_at": None,
        "events": [
            {"time": iso(_days_ago(5)), "location": "深圳市", "description": "快件已揽收"},
            {"time": iso(_days_ago(4)), "location": "深圳转运中心", "description": "快件已发出"},
            {"time": iso(_days_ago(3)), "location": "杭州转运中心", "description": "快件已到达杭州转运中心"},
            {"time": iso(_days_ago(3, 2)), "location": "杭州西湖网点", "description": "快件滞留网点，等待分拣（异常）"},
        ],
    },
    {
        "id": 3,
        "tracking_no": "JD0001112223334",
        "order_id": 1003,
        "order_no": "SO202612010003",
        "carrier": "京东物流",
        "carrier_phone": "950618",
        "status": "pending",
        "current_location": "北京亦庄仓",
        "is_abnormal": False,
        "estimated_delivery_at": _days_ago(0, -48),
        "delivered_at": None,
        "events": [
            {"time": iso(_days_ago(1)), "location": "北京亦庄仓", "description": "订单已进入仓库，等待出库"},
        ],
    },
    {
        "id": 4,
        "tracking_no": "ZTO5566778899001",
        "order_id": 1004,
        "order_no": "SO202610150004",
        "carrier": "中通快递",
        "carrier_phone": "95311",
        "status": "delivered",
        "current_location": "深圳市南山区",
        "is_abnormal": False,
        "estimated_delivery_at": _days_ago(47),
        "delivered_at": _days_ago(47),
        "events": [
            {"time": iso(_days_ago(48)), "location": "广州市", "description": "快件已揽收"},
            {"time": iso(_days_ago(47)), "location": "深圳市南山区", "description": "快件已签收，签收人：本人"},
        ],
    },
]

# ---------------------------------------------------------------------------
# 演示数据：退款 / 投诉 / 工单
# ---------------------------------------------------------------------------

# 演示退款数据
REFUNDS: list[dict[str, Any]] = [
    {
        "id": 1,
        "refund_no": "RF202612010001",
        "order_no": "SO202611290002",
        "order_id": 1002,
        "customer_id": 1,
        "amount": 299.00,
        "reason": "质量问题",
        "description": "手环屏幕出现亮点，申请退款。",
        "status": "pending",
        "eligibility": {
            "eligible": True,
            "reasons": ["签收未超过 7 天", "商品支持 7 天无理由退货"],
            "suggested_amount": 299.00,
        },
        "created_at": _days_ago(1),
    },
    {
        "id": 2,
        "refund_no": "RF202611200002",
        "order_no": "SO202610150004",
        "order_id": 1004,
        "customer_id": 3,
        "amount": 199.00,
        "reason": "不想要了",
        "description": "超出退货时效，申请退款未通过。",
        "status": "rejected",
        "eligibility": {
            "eligible": False,
            "reasons": ["签收已超过 7 天", "商品已拆封使用"],
            "suggested_amount": 0.0,
        },
        "created_at": _days_ago(12),
    },
]

# 演示投诉数据
COMPLAINTS: list[dict[str, Any]] = [
    {
        "id": 1,
        "complaint_no": "CP202612010001",
        "customer_id": 1,
        "order_no": "SO202611290002",
        "category": "logistics",
        "title": "物流滞留三天未派送",
        "content": "我的运动手环显示到杭州西湖网点后一直不派送，已经三天了，联系客服也没人处理，非常失望！",
        "sentiment": "negative",
        "severity": "high",
        "status": "open",
        "solution": None,
        "created_at": _days_ago(1),
    },
    {
        "id": 2,
        "complaint_no": "CP202611260002",
        "customer_id": 2,
        "order_no": "SO202612010003",
        "category": "service",
        "title": "客服响应慢",
        "content": "咨询发货时间，等了很久才有人回复。",
        "sentiment": "neutral",
        "severity": "normal",
        "status": "resolved",
        "solution": "已致歉并补偿 20 元优惠券。",
        "created_at": _days_ago(6),
    },
]

# 演示工单数据
TICKETS: list[dict[str, Any]] = [
    {
        "id": 1,
        "ticket_no": "TK202612010001",
        "title": "物流滞留三天未派送",
        "description": "订单 SO202611290002 物流滞留杭州西湖网点，客户要求尽快派送并给出解释。",
        "category": "logistics",
        "priority": "high",
        "status": "in_progress",
        "source": "chat",
        "customer_id": 1,
        "order_no": "SO202611290002",
        "assignee_id": 2,
        "tags": ["物流异常", "高优先级", "顺丰/圆通"],
        "created_at": _days_ago(1),
        "resolved_at": None,
        "closed_at": None,
    },
    {
        "id": 2,
        "ticket_no": "TK202611250002",
        "title": "发票信息咨询",
        "description": "客户咨询电子发票开具方式。",
        "category": "invoice",
        "priority": "normal",
        "status": "closed",
        "source": "chat",
        "customer_id": 2,
        "order_no": "SO202612010003",
        "assignee_id": 3,
        "tags": ["发票"],
        "created_at": _days_ago(7),
        "resolved_at": _days_ago(6),
        "closed_at": _days_ago(6),
    },
]

# ---------------------------------------------------------------------------
# 演示数据：知识（政策 / FAQ）
# ---------------------------------------------------------------------------

# 演示政策知识数据（无知识库时作为检索兜底）
POLICIES: list[dict[str, Any]] = [
    {
        "title": "七天无理由退货政策",
        "category": "退货",
        "content": (
            "自商品签收之日起 7 个自然日内，商品保持完好、不影响二次销售的情况下，"
            "客户可申请无理由退货。定制类、生鲜类、已激活的数码产品、拆封的贴身用品"
            "不支持无理由退货。黄金会员退货免运费，其他会员需自行承担退回运费。"
        ),
    },
    {
        "title": "退款到账时效",
        "category": "退款",
        "content": (
            "退款审核通过后 1 个工作日内原路退回。支付宝/微信支付通常 1-3 个工作日到账，"
            "银行卡 3-7 个工作日到账。若超时未到账，请提供退款单号联系人工客服核查。"
            "退款金额按实付金额计算，优惠券、积分抵扣部分不退还现金。"
        ),
    },
    {
        "title": "物流异常赔付标准",
        "category": "物流",
        "content": (
            "快件超过承诺时效 48 小时未更新物流信息，视为物流异常。"
            "经核实后可按订单实付金额的 5%-10% 发放补偿（最高 50 元），"
            "或提供等值优惠券；因物流原因导致的商品损坏可全额退款或补发。"
        ),
    },
    {
        "title": "订单修改与取消规则",
        "category": "订单",
        "content": (
            "未发货订单可修改收货地址、联系电话、发票信息，也可直接取消并全额退款；"
            "已发货订单无法修改地址，可联系快递改派或申请拒收后退款；"
            "已签收订单需走退货流程。订单取消后，优惠券在有效期内自动返还。"
        ),
    },
    {
        "title": "会员等级与权益",
        "category": "会员",
        "content": (
            "会员分为普通、白银、黄金、铂金四个等级，按累计消费金额自动升级。"
            "黄金会员享 95 折、全场包邮、专属客服和退货免运费；"
            "铂金会员享 9 折、专属客户经理、极速退款。积分可在下单时抵现，100 积分抵 1 元。"
        ),
    },
    {
        "title": "工单处理时效承诺",
        "category": "工单",
        "content": (
            "普通工单 24 小时内响应，高优先级工单 4 小时内响应，紧急工单 1 小时内响应。"
            "工单处理过程会同步到会话中，客户可在“我的工单”查看进度。"
        ),
    },
]

# 演示 FAQ 数据
FAQS: list[dict[str, Any]] = [
    {
        "question": "如何修改收货地址？",
        "answer": (
            "订单未发货时，可在订单详情页点击“修改地址”，或直接把新地址发给客服由客服修改。"
            "订单已发货时无法直接修改，建议联系快递改派，或拒收后重新下单。"
        ),
        "category": "订单",
    },
    {
        "question": "退款多久能到账？",
        "answer": "审核通过后 1 个工作日内原路退回，支付宝/微信一般 1-3 个工作日，银行卡 3-7 个工作日。",
        "category": "退款",
    },
    {
        "question": "物流信息一直不更新怎么办？",
        "answer": "物流超过 48 小时未更新可判定为异常，客服会联系快递核实；确认丢件可全额退款或补发。",
        "category": "物流",
    },
    {
        "question": "如何联系人工客服？",
        "answer": "在对话中输入“转人工”，或拨打客服热线 400-800-1234（9:00-21:00），黄金及以上会员享专属通道。",
        "category": "服务",
    },
    {
        "question": "会员等级如何提升？",
        "answer": "按累计消费金额自动升级：满 2000 元升白银，满 10000 元升黄金，满 30000 元升铂金。",
        "category": "会员",
    },
    {
        "question": "订单可以取消吗？",
        "answer": "未发货订单可随时取消并全额退款；已发货订单可拒收后退款；已签收订单需申请退货。",
        "category": "订单",
    },
    {
        "question": "支持开发票吗？",
        "answer": "支持电子普通发票和增值税专用发票，可在订单详情页申请，1-3 个工作日开具并发送到邮箱。",
        "category": "发票",
    },
]


# ---------------------------------------------------------------------------
# ORM 对象序列化（工具层使用，保证返回 dict）
# ---------------------------------------------------------------------------


# 统一读取字段值
def _field(value: Any, *names: str, default: Any = None) -> Any:
    """从 ORM 对象或 dict 中读取字段（支持旧演示数据的键名）。"""
    # 按候选字段名依次尝试，取第一个非 None 的值
    for name in names:
        if isinstance(value, dict):
            if name in value and value[name] is not None:
                return value[name]
        else:
            candidate = getattr(value, name, None)
            if candidate is not None:
                return candidate
    return default


# 客户对象序列化
def customer_to_dict(customer: Any) -> dict[str, Any]:
    """客户 ORM 对象 / 演示 dict → 24 表规范字段的 dict。"""
    return {
        "customer_id": _field(customer, "id", "customer_id"),
        "customer_no": _field(customer, "customer_no"),
        "customer_name": _field(customer, "customer_name", "name"),
        "phone": _field(customer, "phone"),
        "email": _field(customer, "email"),
        "gender": _field(customer, "gender"),
        "company": _field(customer, "company"),
        "address": _field(customer, "address"),
        "customer_source": _field(customer, "customer_source"),
        "customer_level": _field(customer, "customer_level"),
        "status": _field(customer, "status", default=1),
        "remark": _field(customer, "remark"),
        "created_at": iso(_field(customer, "created_at")),
    }


# 会员权益序列化
def membership_to_dict(
    level: str | None,
    customer: Any | None = None,
    *,
    membership: Any | None = None,
    total_spent: Any | None = None,
) -> dict[str, Any]:
    """会员等级 → 权益 dict，附带 customer_memberships 的当前状态。"""
    # 优先使用会员表记录中的等级，其次使用入参 level，默认为普通会员
    effective_level = (
        _field(membership, "membership_level", "level")
        or level
        or "normal"
    )
    # 深拷贝权益模板，避免调用方修改污染全局演示数据
    info = copy.deepcopy(
        MEMBERSHIPS.get(effective_level, MEMBERSHIPS["normal"])
    )
    info.update(
        {
            "membership_level": effective_level,
            "customer_id": _field(customer, "id", "customer_id"),
            "customer_name": _field(customer, "customer_name", "name"),
            "points": int(_field(membership, "points", default=_field(customer, "points", default=0)) or 0),
            "growth_value": int(
                _field(membership, "growth_value", default=_field(customer, "growth_value", default=0)) or 0
            ),
            "start_at": iso(_field(membership, "start_at")),
            "expire_at": iso(_field(membership, "expire_at")),
            "status": _field(membership, "status", default=1),
            "total_spent": money(
                total_spent
                if total_spent is not None
                else _field(customer, "total_spent", default=0)
            ),
        }
    )
    return info


# 支付对象序列化
def payment_to_dict(payment: Any) -> dict[str, Any]:
    """支付 ORM 对象 / 演示 dict → payments 规范字段。"""
    return {
        "payment_no": _field(payment, "payment_no"),
        "order_id": _field(payment, "order_id"),
        "amount": money(_field(payment, "amount", default=0)),
        "payment_method": _field(payment, "payment_method", "method"),
        "payment_status": _field(payment, "payment_status", "status"),
        "transaction_no": _field(payment, "transaction_no", "transaction_id"),
        "paid_at": iso(_field(payment, "paid_at")),
        "created_at": iso(_field(payment, "created_at")),
    }


# 物流对象序列化
def logistics_to_dict(item: Any) -> dict[str, Any]:
    """物流 ORM 对象 / 演示 dict → logistics 规范字段。"""
    # tracking_info 可能是 JSON 字段，这里兼容 dict / 缺失 / 非法类型
    info = _field(item, "tracking_info", default={}) or {}
    if not isinstance(info, dict):
        info = {}
    events = info.get("events")
    if not events:
        events = _field(item, "events", default=[]) or []
    # 统一轨迹事件字段名，兼容 time/timestamp、description/status 两种历史命名
    events = [
        {
            "time": event.get("time") or event.get("timestamp"),
            "location": event.get("location"),
            "description": event.get("description") or event.get("status"),
            "issue_type": event.get("issue_type"),
        }
        for event in events
        if isinstance(event, dict)
    ]
    return {
        "logistics_id": _field(item, "id", "logistics_id"),
        "logistics_no": _field(item, "logistics_no", "tracking_no"),
        "order_id": _field(item, "order_id"),
        "carrier": _field(item, "carrier"),
        "shipping_status": _field(item, "shipping_status", "status"),
        "shipping_address": _field(item, "shipping_address"),
        "shipped_at": iso(_field(item, "shipped_at")),
        "delivered_at": iso(_field(item, "delivered_at")),
        "tracking_info": info,
        "events": events,
        "is_abnormal": bool(
            info.get("is_abnormal", _field(item, "is_abnormal", default=False))
        ),
        "current_location": info.get("current_location")
        or _field(item, "current_location"),
        "estimated_delivery_at": iso(
            info.get("estimated_delivery_at")
            or _field(item, "estimated_delivery_at")
        ),
        "carrier_phone": info.get("carrier_phone")
        or _field(item, "carrier_phone"),
    }


# 订单对象序列化
def order_to_dict(
    order: Any,
    *,
    items: Any | None = None,
    payments: Any | None = None,
    logistics: Any | None = None,
    timeline: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """订单 ORM 对象 / 演示 dict → orders + order_items + payments 规范字段。"""
    raw_items = items if items is not None else _field(order, "items", default=[])
    normalized_items: list[dict[str, Any]] = []
    # 兼容 dict（演示数据/JSON）与 ORM 对象两种商品明细来源
    for item in raw_items or []:
        if isinstance(item, dict):
            quantity = int(item.get("quantity", item.get("qty", 1)) or 1)
            unit_price = money(item.get("unit_price", item.get("price", 0)))
            subtotal = money(item.get("subtotal", quantity * unit_price))
            normalized_items.append(
                {
                    "product_code": item.get("product_code") or item.get("sku"),
                    "product_name": item.get("product_name") or item.get("name"),
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "subtotal": subtotal,
                }
            )
        else:
            normalized_items.append(
                {
                    "product_code": getattr(item, "product_code", None),
                    "product_name": getattr(item, "product_name", None),
                    "quantity": int(getattr(item, "quantity", 1) or 1),
                    "unit_price": money(getattr(item, "unit_price", 0)),
                    "subtotal": money(getattr(item, "subtotal", 0)),
                }
            )

    raw_payments = payments if payments is not None else _field(order, "payments", default=[])
    normalized_payments = [payment_to_dict(payment) for payment in raw_payments or []]

    # 推荐时间字段兼容 created_at 与演示数据的 placed_at
    created_at = _field(order, "created_at", "placed_at")
    return {
        "order_id": _field(order, "id", "order_id"),
        "order_no": _field(order, "order_no"),
        "customer_id": _field(order, "customer_id"),
        "order_status": _field(order, "order_status", "status"),
        "total_amount": money(_field(order, "total_amount", default=0)),
        "discount_amount": money(_field(order, "discount_amount", default=0)),
        "payable_amount": money(_field(order, "payable_amount", default=0)),
        "paid_amount": money(_field(order, "paid_amount", default=0)),
        "payment_status": _field(order, "payment_status", default="unpaid"),
        "shipping_address": _field(order, "shipping_address"),
        "remark": _field(order, "remark"),
        "created_at": iso(created_at),
        "updated_at": iso(_field(order, "updated_at")),
        "items": normalized_items,
        "payments": normalized_payments,
        "logistics": logistics_to_dict(logistics) if logistics is not None else None,
        "timeline": timeline or [],
    }


# 退款对象序列化
def refund_to_dict(refund: Any) -> dict[str, Any]:
    """退款 ORM 对象 / 演示 dict → refunds 规范字段。"""
    return {
        "refund_id": _field(refund, "id", "refund_id"),
        "refund_no": _field(refund, "refund_no"),
        "order_id": _field(refund, "order_id"),
        "payment_id": _field(refund, "payment_id"),
        "customer_id": _field(refund, "customer_id"),
        "refund_amount": money(_field(refund, "refund_amount", "amount", default=0)),
        "refund_reason": _field(refund, "refund_reason", "reason"),
        "refund_status": _field(refund, "refund_status", "status"),
        "processed_by": _field(refund, "processed_by", "reviewer_id"),
        "processed_at": iso(_field(refund, "processed_at", "refunded_at")),
        "created_at": iso(_field(refund, "created_at")),
    }


# 投诉对象序列化
def complaint_to_dict(complaint: Any) -> dict[str, Any]:
    """投诉 ORM 对象 / 演示 dict → complaints 规范字段。"""
    return {
        "complaint_id": _field(complaint, "id", "complaint_id"),
        "complaint_no": _field(complaint, "complaint_no"),
        "customer_id": _field(complaint, "customer_id"),
        "order_id": _field(complaint, "order_id"),
        "ticket_id": _field(complaint, "ticket_id"),
        "complaint_type": _field(complaint, "complaint_type", "category"),
        "complaint_content": _field(complaint, "complaint_content", "content"),
        "severity": _field(complaint, "severity", default="normal"),
        "status": _field(complaint, "status"),
        "handler_id": _field(complaint, "handler_id"),
        "resolution": _field(complaint, "resolution", "solution"),
        "resolved_at": iso(_field(complaint, "resolved_at")),
        "created_at": iso(_field(complaint, "created_at")),
        "updated_at": iso(_field(complaint, "updated_at")),
    }


# 工单对象序列化
def ticket_to_dict(ticket: Any) -> dict[str, Any]:
    """工单 ORM 对象 / 演示 dict → tickets 规范字段。"""
    return {
        "ticket_id": _field(ticket, "id", "ticket_id"),
        "ticket_no": _field(ticket, "ticket_no"),
        "customer_id": _field(ticket, "customer_id"),
        "order_id": _field(ticket, "order_id"),
        "conversation_id": _field(ticket, "conversation_id"),
        "title": _field(ticket, "title"),
        "description": _field(ticket, "description"),
        "ticket_type": _field(ticket, "ticket_type", "category"),
        "priority": _field(ticket, "priority"),
        "status": _field(ticket, "status"),
        "source": _field(ticket, "source", default="manual"),
        "assignee_id": _field(ticket, "assignee_id"),
        "created_by": _field(ticket, "created_by", "creator_id"),
        "resolved_at": iso(_field(ticket, "resolved_at")),
        "closed_at": iso(_field(ticket, "closed_at")),
        "created_at": iso(_field(ticket, "created_at")),
        "updated_at": iso(_field(ticket, "updated_at")),
    }


# 拼装订单状态时间线
def build_order_timeline(
    status: str,
    *,
    placed_at: Any = None,
    created_at: Any = None,
    logistics: Any | None = None,
) -> list[dict[str, Any]]:
    """按订单状态与物流事件拼装状态时间线。"""
    timeline: list[dict[str, Any]] = []
    first_time = iso(placed_at) or iso(created_at) or iso(now())
    timeline.append({"time": first_time, "status": "created", "description": "订单已创建"})
    # 订单状态到展示文案的映射
    status_text = {
        "pending": ("pending_payment", "等待买家付款"),
        "pending_payment": ("pending_payment", "等待买家付款"),
        "paid": ("paid", "买家已付款，等待发货"),
        "shipped": ("shipped", "商家已发货"),
        "delivered": ("delivered", "包裹已送达"),
        "completed": ("completed", "订单已完成"),
        "cancelled": ("cancelled", "订单已取消"),
        "refunding": ("refunding", "退款处理中"),
        "refunded": ("refunded", "退款已完成"),
    }.get(status or "")
    if status_text:
        timeline.append(
            {"time": first_time, "status": status_text[0], "description": status_text[1]}
        )
    # 追加物流轨迹事件，形成完整时间线
    if logistics is not None:
        info = _field(logistics, "tracking_info", default={}) or {}
        raw_events = info.get("events") if isinstance(info, dict) else None
        if not raw_events:
            raw_events = _field(logistics, "events", default=[]) or []
        for event in raw_events:
            if not isinstance(event, dict):
                continue
            timeline.append(
                {
                    "time": event.get("time") or event.get("timestamp"),
                    "status": "logistics",
                    "description": f"{event.get('location', '')} {event.get('description', '')}".strip(),
                }
            )
    return timeline


# ---------------------------------------------------------------------------
# 演示数据查找函数（工具回退使用）
# ---------------------------------------------------------------------------


# 查找演示客户
def find_customer(
    *,
    customer_id: int | None = None,
    phone: str | None = None,
    keyword: str | None = None,
) -> dict[str, Any] | None:
    """按客户 ID / 手机号 / 关键词查找演示客户。"""
    ensure_demo_allowed(customer_id or phone or keyword)
    for customer in CUSTOMERS:
        if customer_id is not None and int(customer["id"]) == int(customer_id):
            return copy.deepcopy(customer)
    for customer in CUSTOMERS:
        if phone and customer.get("phone") == phone:
            return copy.deepcopy(customer)
    if keyword:
        for customer in CUSTOMERS:
            text = f"{customer['name']} {customer.get('phone', '')} {customer['customer_no']}"
            if keyword in text:
                return copy.deepcopy(customer)
    return None


# 查找某客户的演示订单
def find_customer_orders(customer_id: int) -> list[dict[str, Any]]:
    """某客户的演示订单列表（按时间倒序）。"""
    ensure_demo_allowed(customer_id)
    return [
        copy.deepcopy(order)
        for order in ORDERS
        if int(order["customer_id"]) == int(customer_id)
    ]


# 校验演示记录归属
def _owned(record: dict[str, Any], customer_id: int | None) -> bool:
    """演示数据归属校验：未指定客户时放行，指定时必须匹配。"""
    if customer_id is None:
        return True
    try:
        return int(record.get("customer_id")) == int(customer_id)
    except (TypeError, ValueError):
        return False


# 查找演示订单
def find_order(
    *,
    order_no: str | None = None,
    customer_id: int | None = None,
    keyword: str | None = None,
) -> dict[str, Any] | None:
    """按订单号 / 客户 / 关键词查找演示订单（带客户归属校验）。"""
    ensure_demo_allowed(order_no or customer_id or keyword)
    if order_no:
        normalized = order_no.strip().upper()
        for order in ORDERS:
            if order["order_no"].upper() == normalized and _owned(
                order, customer_id
            ):
                return copy.deepcopy(order)
        # 支持模糊：用户可能只记得后几位
        for order in ORDERS:
            if (
                normalized
                and normalized in order["order_no"]
                and _owned(order, customer_id)
            ):
                return copy.deepcopy(order)
        return None
    if customer_id is not None:
        candidates = find_customer_orders(customer_id)
        if candidates:
            return sorted(candidates, key=lambda item: item["id"], reverse=True)[0]
    if keyword:
        for order in ORDERS:
            item_names = " ".join(str(item.get("name", "")) for item in order.get("items", []))
            text = (
                f"{order['order_no']} {item_names} "
                f"{order.get('receiver_name', '')} {order.get('remark', '')}"
            )
            if keyword in text:
                return copy.deepcopy(order)
    return None


# 按主键查找演示订单
def find_order_by_id(order_id: int) -> dict[str, Any] | None:
    """按主键查找演示订单。"""
    ensure_demo_allowed(order_id)
    for order in ORDERS:
        if int(order["id"]) == int(order_id):
            return copy.deepcopy(order)
    return None


# 查找演示物流
def find_logistics(
    *,
    order_no: str | None = None,
    tracking_no: str | None = None,
    customer_id: int | None = None,
) -> dict[str, Any] | None:
    """查找演示物流记录（支持订单号 / 运单号 / 客户，带归属校验）。"""
    ensure_demo_allowed(tracking_no or order_no or customer_id)
    if tracking_no:
        for item in LOGISTICS:
            if item["tracking_no"].upper() != tracking_no.strip().upper():
                continue
            if customer_id is None:
                return copy.deepcopy(item)
            order = find_order(order_no=item.get("order_no"))
            if order is not None and _owned(order, customer_id):
                return copy.deepcopy(item)
            return None
        return None
    order = None
    if order_no:
        order = find_order(order_no=order_no, customer_id=customer_id)
    elif customer_id is not None:
        order = find_order(customer_id=customer_id)
    if order is None:
        return None
    for item in LOGISTICS:
        if item["order_no"] == order["order_no"]:
            return copy.deepcopy(item)
    return None


# 查找演示支付记录
def find_payment(
    *, order_no: str | None = None, customer_id: int | None = None
) -> dict[str, Any] | None:
    """查找演示支付记录。"""
    ensure_demo_allowed(order_no or customer_id)
    if order_no:
        for item in PAYMENTS:
            if item["order_no"].upper() == order_no.strip().upper():
                return copy.deepcopy(item)
    if customer_id is not None:
        orders = {order["order_no"] for order in find_customer_orders(customer_id)}
        for item in PAYMENTS:
            if item["order_no"] in orders:
                return copy.deepcopy(item)
    return None


# 查找演示退款记录
def find_refund(
    *,
    refund_no: str | None = None,
    order_no: str | None = None,
    customer_id: int | None = None,
) -> dict[str, Any] | None:
    """查找演示退款记录（带客户归属校验）。"""
    ensure_demo_allowed(refund_no or order_no or customer_id)
    if refund_no:
        for item in REFUNDS:
            if item["refund_no"].upper() == refund_no.strip().upper():
                return copy.deepcopy(item) if _owned(item, customer_id) else None
        return None
    if order_no:
        for item in REFUNDS:
            if item["order_no"].upper() == order_no.strip().upper():
                return copy.deepcopy(item) if _owned(item, customer_id) else None
        return None
    if customer_id is not None:
        candidates = [
            item for item in REFUNDS if int(item["customer_id"]) == int(customer_id)
        ]
        if candidates:
            return copy.deepcopy(sorted(candidates, key=lambda x: x["id"], reverse=True)[0])
    return None


# 查找演示投诉记录
def find_complaint(
    *,
    complaint_no: str | None = None,
    customer_id: int | None = None,
    keyword: str | None = None,
) -> dict[str, Any] | None:
    """查找演示投诉记录。"""
    ensure_demo_allowed(complaint_no or customer_id or keyword)
    if complaint_no:
        for item in COMPLAINTS:
            if item["complaint_no"].upper() == complaint_no.strip().upper():
                return copy.deepcopy(item) if _owned(item, customer_id) else None
        return None
    candidates = list(COMPLAINTS)
    if customer_id is not None:
        candidates = [item for item in candidates if int(item["customer_id"]) == int(customer_id)]
    if keyword:
        candidates = [
            item
            for item in candidates
            if keyword in f"{item['title']} {item['content']}"
        ]
    if candidates:
        return copy.deepcopy(sorted(candidates, key=lambda x: x["id"], reverse=True)[0])
    return None


# 查找演示工单记录
def find_ticket(
    *,
    ticket_no: str | None = None,
    customer_id: int | None = None,
    order_no: str | None = None,
) -> dict[str, Any] | None:
    """查找演示工单。"""
    ensure_demo_allowed(ticket_no or customer_id or order_no)
    if ticket_no:
        for item in TICKETS:
            if item["ticket_no"].upper() == ticket_no.strip().upper():
                return copy.deepcopy(item) if _owned(item, customer_id) else None
        return None
    candidates = list(TICKETS)
    if customer_id is not None:
        candidates = [item for item in candidates if item.get("customer_id") == customer_id]
    if order_no:
        candidates = [item for item in candidates if item.get("order_no") == order_no]
    if candidates:
        return copy.deepcopy(sorted(candidates, key=lambda x: x["id"], reverse=True)[0])
    return None


# 检索演示政策
def search_policies(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    """在演示政策中做关键词匹配。"""
    ensure_demo_allowed(query)
    tokens = _tokens(query)
    scored: list[tuple[float, dict[str, Any]]] = []
    for policy in POLICIES:
        text = f"{policy['title']} {policy['category']} {policy['content']}"
        score = _overlap(tokens, text)
        if score > 0:
            scored.append((score, policy))
    scored.sort(key=lambda item: item[0], reverse=True)
    results = []
    for score, policy in scored[: max(1, top_k)]:
        item = copy.deepcopy(policy)
        item["score"] = round(min(1.0, score), 4)
        item["source"] = "builtin-policy"
        results.append(item)
    return results


# 检索演示 FAQ
def search_faqs(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    """在演示 FAQ 中做关键词匹配。"""
    ensure_demo_allowed(query)
    tokens = _tokens(query)
    scored: list[tuple[float, dict[str, Any]]] = []
    for faq in FAQS:
        text = f"{faq['question']} {faq['answer']} {faq['category']}"
        score = _overlap(tokens, text)
        if score > 0:
            scored.append((score, faq))
    scored.sort(key=lambda item: item[0], reverse=True)
    results = []
    for score, faq in scored[: max(1, top_k)]:
        item = copy.deepcopy(faq)
        item["score"] = round(min(1.0, score), 4)
        item["source"] = "builtin-faq"
        results.append(item)
    return results


# 演示 dict 转属性对象
def as_object(payload: dict[str, Any]) -> Any:
    """把演示 dict 包装成属性访问对象，复用 ORM 序列化函数。"""

    class _Obj:
        pass

    obj = _Obj()
    obj.__dict__.update(payload)
    if "id" in payload:
        obj.id = payload["id"]
    return obj


# 组装演示订单详情
def demo_order_detail(order: dict[str, Any]) -> dict[str, Any]:
    """演示订单 → 完整订单 dict（含物流与状态时间线）。"""
    logistics = next(
        (item for item in LOGISTICS if item["order_no"] == order["order_no"]), None
    )
    data = order_to_dict(
        as_object(order),
        logistics=as_object(logistics) if logistics else None,
        timeline=build_order_timeline(
            order.get("status", ""),
            placed_at=order.get("placed_at"),
            logistics=as_object(logistics) if logistics else None,
        ),
    )
    data["source"] = "demo"
    return data


# 组装演示物流详情
def demo_logistics_detail(item: dict[str, Any]) -> dict[str, Any]:
    """演示物流 → dict（附带订单摘要与异常判断）。"""
    data = logistics_to_dict(as_object(item))
    order = next(
        (order for order in ORDERS if order["order_no"] == item.get("order_no")), None
    )
    data["order_no"] = item.get("order_no")
    data["order"] = (
        {
            "order_no": order["order_no"],
            "order_status": order.get("order_status") or order.get("status"),
            "payable_amount": money(order["payable_amount"]),
            "shipping_address": order.get("shipping_address"),
        }
        if order
        else None
    )
    data["abnormal_analysis"] = analyze_logistics_abnormal(data)
    data["source"] = "demo"
    return data


# 物流异常分析
def analyze_logistics_abnormal(data: dict[str, Any]) -> dict[str, Any]:
    """根据物流状态给出异常判断与建议（工具与子 Agent 共用）。"""
    status = str(data.get("shipping_status") or data.get("status") or "").lower()
    is_abnormal = bool(data.get("is_abnormal")) or status in {"delayed", "exception", "lost"}
    events = data.get("events") or []
    last_event_time = events[-1].get("time") if events else None
    stale_hours: float | None = None
    if last_event_time:
        try:
            last_dt = datetime.fromisoformat(str(last_event_time))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            stale_hours = round((now() - last_dt).total_seconds() / 3600, 1)
        except (TypeError, ValueError):
            stale_hours = None
    if stale_hours is not None and stale_hours >= 48:
        is_abnormal = True
    suggestions: list[str] = []
    if is_abnormal:
        suggestions = [
            "联系承运商核实包裹状态并催促派送",
            "向客户同步异常原因与预计派送时间",
            "若 24 小时内仍无进展，按物流异常补偿标准发放补偿或补发",
        ]
    return {
        "is_abnormal": is_abnormal,
        "status": status or "unknown",
        "stale_hours": stale_hours,
        "suggestions": suggestions,
    }


# 生成演示业务单号
def next_serial(prefix: str, existing: int = 0) -> str:
    """生成演示用业务单号，例如 ``TK202612030001``。"""
    stamp = now().strftime("%Y%m%d")
    return f"{prefix}{stamp}{existing + 1:04d}"


# 中英文混合分词
def _tokens(text: str) -> set[str]:
    """中英文混合分词：英文按词，中文按字 + 2-gram。"""
    text = (text or "").lower()
    words = set(re.findall(r"[a-z0-9]+", text))
    chinese = re.findall(r"[\u4e00-\u9fff]", text)
    words.update(chinese)
    for index in range(len(chinese) - 1):
        words.add(chinese[index] + chinese[index + 1])
    return words


# 计算关键词重合度
def _overlap(tokens: set[str], text: str) -> float:
    """计算查询词与文本的重合度（0~1）。"""
    if not tokens:
        return 0.0
    text_tokens = _tokens(text)
    if not text_tokens:
        return 0.0
    return len(tokens & text_tokens) / len(tokens)
