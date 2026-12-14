/**
 * 全局常量：状态字典、菜单配置、示例问题、权限矩阵等。
 * 状态值严格对齐后端 app/core/constants.py，标签为中文展示文案。
 */

/** 通用分页可选每页条数 */
export const PAGE_SIZES = [10, 20, 50, 100]

/** 订单状态 */
export const ORDER_STATUS = {
  pending_payment: { label: '待支付', type: 'warning' },
  paid: { label: '已支付', type: 'primary' },
  shipped: { label: '已发货', type: 'primary' },
  delivered: { label: '已送达', type: 'success' },
  completed: { label: '已完成', type: 'success' },
  cancelled: { label: '已取消', type: 'info' },
  refunding: { label: '退款中', type: 'warning' },
  refunded: { label: '已退款', type: 'info' }
}

/** 工单状态（看板按此顺序分列） */
export const TICKET_STATUS = {
  open: { label: '待处理', type: 'danger' },
  assigned: { label: '已分配', type: 'warning' },
  in_progress: { label: '处理中', type: 'primary' },
  pending_customer: { label: '待客户反馈', type: 'warning' },
  escalated: { label: '已升级', type: 'danger' },
  resolved: { label: '已解决', type: 'success' },
  closed: { label: '已关闭', type: 'info' }
}

/** 会话状态 */
export const CONVERSATION_STATUS = {
  active: { label: '进行中', type: 'success' },
  closed: { label: '已结束', type: 'info' },
  ended: { label: '已结束', type: 'info' }
}

/** 工单优先级 */
export const TICKET_PRIORITY = {
  low: { label: '低', type: 'info' },
  normal: { label: '中', type: 'primary' },
  high: { label: '高', type: 'warning' },
  urgent: { label: '紧急', type: 'danger' }
}

/** 退款状态 */
export const REFUND_STATUS = {
  pending: { label: '待审核', type: 'warning' },
  approved: { label: '已通过', type: 'success' },
  rejected: { label: '已驳回', type: 'danger' },
  processing: { label: '退款中', type: 'primary' },
  succeeded: { label: '退款成功', type: 'success' },
  failed: { label: '退款失败', type: 'danger' }
}

/** Agent 任务状态 */
export const TASK_STATUS = {
  pending: { label: '排队中', type: 'info' },
  running: { label: '运行中', type: 'primary' },
  succeeded: { label: '已完成', type: 'success' },
  failed: { label: '失败', type: 'danger' },
  cancelled: { label: '已取消', type: 'info' },
  waiting_approval: { label: '待审批', type: 'warning' }
}

/** 人工审批状态 */
export const APPROVAL_STATUS = {
  pending: { label: '待审批', type: 'warning' },
  approved: { label: '已同意', type: 'success' },
  rejected: { label: '已驳回', type: 'danger' },
  expired: { label: '已过期', type: 'info' }
}

/** 物流状态 */
export const LOGISTICS_STATUS = {
  pending: { label: '待发货', type: 'info' },
  picked_up: { label: '已揽收', type: 'primary' },
  in_transit: { label: '运输中', type: 'primary' },
  out_for_delivery: { label: '派送中', type: 'warning' },
  delivered: { label: '已签收', type: 'success' },
  exception: { label: '异常', type: 'danger' },
  returned: { label: '已退回', type: 'info' }
}

/** 投诉状态 */
export const COMPLAINT_STATUS = {
  open: { label: '待处理', type: 'danger' },
  analyzing: { label: '分析中', type: 'primary' },
  processing: { label: '处理中', type: 'warning' },
  resolved: { label: '已解决', type: 'success' },
  closed: { label: '已关闭', type: 'info' }
}

/** 投诉严重程度 */
export const COMPLAINT_SEVERITY = {
  low: { label: '轻微', type: 'info' },
  normal: { label: '一般', type: 'primary' },
  high: { label: '严重', type: 'warning' },
  critical: { label: '危急', type: 'danger' }
}

/** 会员等级 */
export const MEMBER_LEVEL = {
  normal: { label: '普通会员', type: 'info' },
  silver: { label: '白银会员', type: 'primary' },
  gold: { label: '黄金会员', type: 'warning' },
  platinum: { label: '铂金会员', type: 'success' },
  diamond: { label: '钻石会员', type: 'danger' }
}

/** 用户角色（顺序与后端 RBAC 种子一致） */
export const ROLE = {
  admin: { label: '管理员', type: 'danger' },
  supervisor: { label: '客服主管', type: 'warning' },
  agent: { label: '客服', type: 'primary' },
  ticket_handler: { label: '工单处理', type: 'success' },
  customer: { label: '客户', type: 'info' }
}

/** Agent 运行状态 */
export const AGENT_STATUS = {
  created: { label: '已创建', type: 'info' },
  initializing: { label: '初始化中', type: 'warning' },
  ready: { label: '就绪', type: 'success' },
  running: { label: '运行中', type: 'primary' },
  paused: { label: '已暂停', type: 'warning' },
  stopped: { label: '已停止', type: 'info' },
  failed: { label: '异常', type: 'danger' },
  destroyed: { label: '已销毁', type: 'info' }
}

/** 工具风险等级 */
export const RISK_LEVEL = {
  low: { label: '低风险', type: 'success' },
  medium: { label: '中风险', type: 'warning' },
  high: { label: '高风险', type: 'danger' }
}

/** 事件类型中文名（后端 constants.EventType） */
export const EVENT_TYPE_LABEL = {
  'task.created': '任务创建',
  'task.started': '任务开始',
  'task.progress': '任务进度',
  'task.completed': '任务完成',
  'task.failed': '任务失败',
  'agent.thinking': 'Agent 思考',
  'agent.message': 'Agent 回复',
  'tool.call': '工具调用',
  'tool.result': '工具结果',
  'approval.required': '待人工审批',
  'approval.decided': '审批完成',
  'message.created': '消息创建',
  'logistics.alert': '物流异常',
  'system.event': '系统事件'
}

/** 分类 → 字典，供 StatusTag / 筛选项复用 */
export const STATUS_DICT = {
  order: ORDER_STATUS,
  ticket: TICKET_STATUS,
  priority: TICKET_PRIORITY,
  refund: REFUND_STATUS,
  task: TASK_STATUS,
  approval: APPROVAL_STATUS,
  logistics: LOGISTICS_STATUS,
  complaint: COMPLAINT_STATUS,
  conversation: CONVERSATION_STATUS,
  severity: COMPLAINT_SEVERITY,
  member: MEMBER_LEVEL,
  role: ROLE,
  agent: AGENT_STATUS,
  risk: RISK_LEVEL
}

/**
 * 解析状态展示信息。
 * @param {string} category 状态分类（order/ticket/refund/task/approval/...）
 * @param {string} value 后端状态值
 * @returns {{label: string, type: string}}
 */
export function resolveStatus(category, value) {
  const dict = STATUS_DICT[category] || {}
  if (dict[value]) return dict[value]
  if (!value) return { label: '未知', type: 'info' }
  return { label: String(value), type: 'info' }
}

/** 生成 el-select 选项 */
export function statusOptions(category) {
  const dict = STATUS_DICT[category] || {}
  return Object.entries(dict).map(([value, item]) => ({ value, label: item.label }))
}

/** 订单状态选项 */
export const ORDER_STATUS_OPTIONS = statusOptions('order')
/** 工单状态选项 */
export const TICKET_STATUS_OPTIONS = statusOptions('ticket')
/** 工单优先级选项 */
export const PRIORITY_OPTIONS = statusOptions('priority')
/** 退款状态选项 */
export const REFUND_STATUS_OPTIONS = statusOptions('refund')
/** 任务状态选项 */
export const TASK_STATUS_OPTIONS = statusOptions('task')
/** 会员等级选项 */
export const MEMBER_LEVEL_OPTIONS = statusOptions('member')
/** 角色选项 */
export const ROLE_OPTIONS = statusOptions('role')
/** 投诉状态选项 */
export const COMPLAINT_STATUS_OPTIONS = statusOptions('complaint')
/** 审批状态选项 */
export const APPROVAL_STATUS_OPTIONS = statusOptions('approval')
/** 物流状态选项 */
export const LOGISTICS_STATUS_OPTIONS = statusOptions('logistics')

/** 工单看板列顺序 */
export const TICKET_BOARD_COLUMNS = ['open', 'assigned', 'in_progress', 'pending_customer', 'escalated', 'resolved', 'closed']

/** 侧边栏菜单分组（概览 / 智能客服 / 业务管理 / Agent / Harness / 知识库 / 权限审批 / 系统监控） */
export const MENU_GROUPS = [
  {
    title: '概览',
    icon: 'Odometer',
    items: [{ title: '工作台', path: '/dashboard', icon: 'Odometer' }]
  },
  {
    title: '智能客服',
    icon: 'ChatDotRound',
    items: [
      { title: '在线会话', path: '/chat', icon: 'ChatDotRound' },
      { title: '历史会话', path: '/chat/history', icon: 'ChatLineSquare' }
    ]
  },
  {
    title: '业务管理',
    icon: 'Tickets',
    items: [
      { title: '客户管理', path: '/customers', icon: 'User' },
      { title: '订单管理', path: '/orders', icon: 'Goods' },
      { title: '物流管理', path: '/logistics', icon: 'Van' },
      { title: '退款管理', path: '/refunds', icon: 'Money' },
      { title: '投诉管理', path: '/complaints', icon: 'Warning' },
      { title: '工单列表', path: '/tickets', icon: 'Tickets' },
      { title: '工单看板', path: '/tickets/board', icon: 'Grid' }
    ]
  },
  {
    title: 'Agent 管理',
    icon: 'Cpu',
    items: [{ title: 'Agent 列表', path: '/agents', icon: 'Cpu' }]
  },
  {
    title: 'Harness 管理',
    icon: 'Setting',
    items: [
      { title: '总览', path: '/harness', icon: 'DataLine' },
      { title: 'Runtime', path: '/harness/runtime', icon: 'VideoPlay' },
      { title: '生命周期', path: '/harness/lifecycle', icon: 'Refresh' },
      { title: '工具管理', path: '/harness/tools', icon: 'Tools' },
      { title: '权限策略', path: '/harness/permissions', icon: 'Key' },
      { title: '记忆管理', path: '/harness/memory', icon: 'Memo' },
      { title: '技能管理', path: '/harness/skills', icon: 'MagicStick' },
      { title: '事件管理', path: '/harness/events', icon: 'Bell' },
      { title: '状态管理', path: '/harness/state', icon: 'Files' }
    ]
  },
  {
    title: '知识库',
    icon: 'Reading',
    items: [
      { title: '知识总览', path: '/knowledge', icon: 'Reading' },
      { title: '文档管理', path: '/knowledge/documents', icon: 'Document' },
      { title: '检索测试', path: '/knowledge/retrieval', icon: 'Search' }
    ]
  },
  {
    title: '权限审批',
    icon: 'Lock',
    items: [
      { title: '角色管理', path: '/permission/roles', icon: 'UserFilled' },
      { title: '权限配置', path: '/permission/manage', icon: 'Lock' },
      { title: '审批中心', path: '/permission/approvals', icon: 'Stamp' },
      { title: '用户管理', path: '/users', icon: 'Avatar' }
    ]
  },
  {
    title: '系统监控',
    icon: 'Monitor',
    items: [
      { title: '监控总览', path: '/monitor/dashboard', icon: 'DataAnalysis' },
      { title: '异常监控', path: '/monitor/exceptions', icon: 'WarningFilled' },
      { title: '任务监控', path: '/monitor/tasks', icon: 'List' },
      { title: '事件追踪', path: '/monitor/events', icon: 'Connection' },
      { title: '执行日志', path: '/monitor/logs', icon: 'Document' },
      { title: '性能指标', path: '/monitor/performance', icon: 'TrendCharts' }
    ]
  }
]

/** 聊天页示例问题 */
export const EXAMPLE_QUESTIONS = [
  '帮我查一下订单 ORD20261203001 的物流',
  '我要申请退款',
  '我的包裹一直没到，帮我看看物流异常',
  '我要投诉配送员服务态度',
  '你们支持七天无理由退货吗？',
  '帮我创建一个工单，升级处理'
]

/** 权限矩阵：资源 → 可用动作（权限配置页使用） */
export const PERMISSION_RESOURCES = [
  { resource: 'customer', label: '客户', actions: ['read', 'write', 'delete'] },
  { resource: 'order', label: '订单', actions: ['read', 'write', 'cancel'] },
  { resource: 'logistics', label: '物流', actions: ['read', 'write'] },
  { resource: 'refund', label: '退款', actions: ['read', 'approve', 'reject'] },
  { resource: 'complaint', label: '投诉', actions: ['read', 'write', 'analyze'] },
  { resource: 'ticket', label: '工单', actions: ['read', 'write', 'assign', 'close'] },
  { resource: 'agent', label: 'Agent', actions: ['read', 'write', 'run'] },
  { resource: 'harness', label: 'Harness', actions: ['read', 'config'] },
  { resource: 'knowledge', label: '知识库', actions: ['read', 'write', 'delete'] },
  { resource: 'tool', label: '工具', actions: ['read', 'execute'] },
  { resource: 'permission', label: '权限', actions: ['read', 'write', 'approve'] },
  { resource: 'monitor', label: '监控', actions: ['read'] }
]

/** 动作中文名 */
export const ACTION_LABEL = {
  read: '查看',
  write: '编辑',
  delete: '删除',
  cancel: '取消',
  approve: '通过',
  reject: '驳回',
  assign: '分配',
  close: '关闭',
  run: '运行',
  config: '配置',
  execute: '执行',
  analyze: '分析'
}

/** SSE 事件类型中文名 */
export const SSE_EVENT_LABEL = {
  thinking: '思考',
  plan: '计划',
  tool_call: '工具调用',
  tool_result: '工具结果',
  message: '回答',
  done: '完成',
  error: '错误'
}
