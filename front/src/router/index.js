/** 路由表：全部页面动态 import 懒加载，meta.title/meta.icon 供菜单与面包屑使用。 */

import { createRouter, createWebHistory } from 'vue-router'
import { setupRouterGuard } from './permission'

const MainLayout = () => import('@/layouts/MainLayout.vue')
const AuthLayout = () => import('@/layouts/AuthLayout.vue')

const routes = [
  {
    path: '/login',
    component: AuthLayout,
    children: [
      {
        path: '',
        name: 'Login',
        component: () => import('@/views/auth/Login.vue'),
        meta: { title: '登录', public: true }
      }
    ]
  },
  {
    path: '/register',
    component: AuthLayout,
    children: [
      {
        path: '',
        name: 'Register',
        component: () => import('@/views/auth/Register.vue'),
        meta: {title: '注册账号', public: true}
      }
    ]
  },
  {
    path: '/',
    component: MainLayout,
    redirect: '/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/dashboard/Dashboard.vue'),
        meta: { title: '工作台', icon: 'Odometer' }
      },
      {
        path: 'chat',
        name: 'CustomerChat',
        component: () => import('@/views/chat/CustomerChat.vue'),
        meta: { title: '智能客服', icon: 'ChatDotRound' }
      },
      {
        path: 'chat/history',
        name: 'ChatHistory',
        component: () => import('@/views/chat/ChatHistory.vue'),
        meta: { title: '历史会话', icon: 'ChatLineSquare' }
      },
      {
        path: 'customers',
        name: 'CustomerList',
        component: () => import('@/views/customer/CustomerList.vue'),
        meta: { title: '客户管理', icon: 'User' }
      },
      {
        path: 'customers/:id',
        name: 'CustomerDetail',
        component: () => import('@/views/customer/CustomerDetail.vue'),
        meta: { title: '客户详情', icon: 'User' }
      },
      {
        path: 'customers/:id/history',
        name: 'CustomerHistory',
        component: () => import('@/views/customer/CustomerHistory.vue'),
        meta: { title: '客户历史记录', icon: 'Clock' }
      },
      {
        path: 'orders',
        name: 'OrderList',
        component: () => import('@/views/order/OrderList.vue'),
        meta: { title: '订单管理', icon: 'Goods' }
      },
      {
        path: 'orders/:id',
        name: 'OrderDetail',
        component: () => import('@/views/order/OrderDetail.vue'),
        meta: { title: '订单详情', icon: 'Goods' }
      },
      {
        path: 'logistics',
        name: 'LogisticsList',
        component: () => import('@/views/logistics/LogisticsList.vue'),
        meta: { title: '物流管理', icon: 'Van' }
      },
      {
        path: 'logistics/:id',
        name: 'LogisticsDetail',
        component: () => import('@/views/logistics/LogisticsDetail.vue'),
        meta: { title: '物流详情', icon: 'Van' }
      },
      {
        path: 'refunds',
        name: 'RefundList',
        component: () => import('@/views/refund/RefundList.vue'),
        meta: { title: '退款管理', icon: 'Money' }
      },
      {
        path: 'refunds/:id',
        name: 'RefundDetail',
        component: () => import('@/views/refund/RefundDetail.vue'),
        meta: { title: '退款详情', icon: 'Money' }
      },
      {
        path: 'refunds/:id/approval',
        name: 'RefundApproval',
        component: () => import('@/views/refund/RefundApproval.vue'),
        meta: { title: '退款审批', icon: 'Stamp' }
      },
      {
        path: 'complaints',
        name: 'ComplaintList',
        component: () => import('@/views/complaint/ComplaintList.vue'),
        meta: { title: '投诉管理', icon: 'Warning' }
      },
      {
        path: 'complaints/:id',
        name: 'ComplaintDetail',
        component: () => import('@/views/complaint/ComplaintDetail.vue'),
        meta: { title: '投诉详情', icon: 'Warning' }
      },
      {
        path: 'tickets',
        name: 'TicketList',
        component: () => import('@/views/ticket/TicketList.vue'),
        meta: { title: '工单列表', icon: 'Tickets' }
      },
      {
        path: 'tickets/board',
        name: 'TicketBoard',
        component: () => import('@/views/ticket/TicketBoard.vue'),
        meta: { title: '工单看板', icon: 'Grid' }
      },
      {
        path: 'tickets/:id',
        name: 'TicketDetail',
        component: () => import('@/views/ticket/TicketDetail.vue'),
        meta: { title: '工单详情', icon: 'Tickets' }
      },
      {
        path: 'agents',
        name: 'AgentList',
        component: () => import('@/views/agent/AgentList.vue'),
        meta: { title: 'Agent 列表', icon: 'Cpu' }
      },
      {
        path: 'agents/:id',
        name: 'AgentDetail',
        component: () => import('@/views/agent/AgentDetail.vue'),
        meta: { title: 'Agent 详情', icon: 'Cpu' }
      },
      {
        path: 'agents/:id/config',
        name: 'AgentConfig',
        component: () => import('@/views/agent/AgentConfig.vue'),
        meta: { title: 'Agent 配置', icon: 'Setting' }
      },
      {
        path: 'agents/:id/tasks',
        name: 'AgentTasks',
        component: () => import('@/views/agent/AgentTasks.vue'),
        meta: { title: 'Agent 任务', icon: 'List' }
      },
      {
        path: 'harness',
        name: 'HarnessOverview',
        component: () => import('@/views/harness/HarnessOverview.vue'),
        meta: { title: 'Harness 总览', icon: 'DataLine' }
      },
      {
        path: 'harness/runtime',
        name: 'HarnessRuntime',
        component: () => import('@/views/harness/Runtime.vue'),
        meta: { title: 'Runtime 管理', icon: 'VideoPlay' }
      },
      {
        path: 'harness/lifecycle',
        name: 'HarnessLifecycle',
        component: () => import('@/views/harness/Lifecycle.vue'),
        meta: { title: '生命周期管理', icon: 'Refresh' }
      },
      {
        path: 'harness/tools',
        name: 'HarnessTools',
        component: () => import('@/views/harness/ToolManager.vue'),
        meta: { title: '工具管理', icon: 'Tools' }
      },
      {
        path: 'harness/permissions',
        name: 'HarnessPermissions',
        component: () => import('@/views/harness/PermissionManager.vue'),
        meta: { title: '权限策略', icon: 'Key' }
      },
      {
        path: 'harness/memory',
        name: 'HarnessMemory',
        component: () => import('@/views/harness/MemoryManager.vue'),
        meta: { title: '记忆管理', icon: 'Memo' }
      },
      {
        path: 'harness/skills',
        name: 'HarnessSkills',
        component: () => import('@/views/harness/SkillManager.vue'),
        meta: { title: '技能管理', icon: 'MagicStick' }
      },
      {
        path: 'harness/events',
        name: 'HarnessEvents',
        component: () => import('@/views/harness/EventManager.vue'),
        meta: { title: '事件管理', icon: 'Bell' }
      },
      {
        path: 'harness/state',
        name: 'HarnessState',
        component: () => import('@/views/harness/StateManager.vue'),
        meta: { title: '状态管理', icon: 'Files' }
      },
      {
        path: 'knowledge',
        name: 'KnowledgeList',
        component: () => import('@/views/knowledge/KnowledgeList.vue'),
        meta: { title: '知识总览', icon: 'Reading' }
      },
      {
        path: 'knowledge/documents',
        name: 'DocumentManage',
        component: () => import('@/views/knowledge/DocumentManage.vue'),
        meta: { title: '文档管理', icon: 'Document' }
      },
      {
        path: 'knowledge/retrieval',
        name: 'RetrievalTest',
        component: () => import('@/views/knowledge/RetrievalTest.vue'),
        meta: { title: '检索测试', icon: 'Search' }
      },
      {
        path: 'permission',
        redirect: '/permission/roles'
      },
      {
        path: 'permission/roles',
        name: 'RoleManage',
        component: () => import('@/views/permission/RoleManage.vue'),
        meta: { title: '角色管理', icon: 'UserFilled' }
      },
      {
        path: 'permission/manage',
        name: 'PermissionManage',
        component: () => import('@/views/permission/PermissionManage.vue'),
        meta: { title: '权限配置', icon: 'Lock' }
      },
      {
        path: 'permission/approvals',
        name: 'ApprovalCenter',
        component: () => import('@/views/permission/ApprovalCenter.vue'),
        meta: { title: '审批中心', icon: 'Stamp' }
      },
      {
        path: 'monitor',
        redirect: '/monitor/dashboard'
      },
      {
        path: 'monitor/dashboard',
        name: 'MonitorDashboard',
        component: () => import('@/views/monitor/MonitorDashboard.vue'),
        meta: { title: '监控总览', icon: 'DataAnalysis' }
      },
      {
        path: 'monitor/tasks',
        name: 'TaskMonitor',
        component: () => import('@/views/monitor/TaskMonitor.vue'),
        meta: { title: '任务监控', icon: 'List' }
      },
      {
        path: 'monitor/exceptions',
        name: 'ExceptionMonitor',
        component: () => import('@/views/monitor/ExceptionMonitor.vue'),
        meta: { title: '异常监控', icon: 'WarningFilled' }
      },
      {
        path: 'monitor/events',
        name: 'EventTrace',
        component: () => import('@/views/monitor/EventTrace.vue'),
        meta: { title: '事件追踪', icon: 'Connection' }
      },
      {
        path: 'monitor/logs',
        name: 'ExecutionLogs',
        component: () => import('@/views/monitor/ExecutionLogs.vue'),
        meta: { title: '执行日志', icon: 'Document' }
      },
      {
        path: 'monitor/performance',
        name: 'PerformanceMonitor',
        component: () => import('@/views/monitor/PerformanceMonitor.vue'),
        meta: { title: '性能指标', icon: 'TrendCharts' }
      },
      {
        path: 'users',
        name: 'UserList',
        component: () => import('@/views/user/UserList.vue'),
        meta: { title: '用户管理', icon: 'Avatar' }
      },
      {
        path: 'profile',
        name: 'UserProfile',
        component: () => import('@/views/user/UserProfile.vue'),
        meta: { title: '个人中心', icon: 'UserFilled' }
      },
      {
        path: '403',
        name: 'Forbidden',
        component: () => import('@/views/error/Forbidden.vue'),
        meta: { title: '无权访问', icon: 'Lock' }
      }
    ]
  },
  // 404 兜底：统一回到工作台（避免空白页）
  {
    path: '/:pathMatch(.*)*',
    redirect: '/dashboard'
  }
]

// ---------------------------------------------------------------------------
// 角色访问控制：按路径为路由补充 meta.roles（后端仍做最终数据范围校验）
// ---------------------------------------------------------------------------
const ALL_ROLES = ['admin', 'supervisor', 'agent', 'ticket_handler', 'customer']
const STAFF_ROLES = ['admin', 'supervisor', 'agent', 'ticket_handler']

function rolesForPath(path) {
  const value = String(path || '')
  if (['dashboard', 'chat', 'chat/history', 'profile', '403'].includes(value)) {
    return ALL_ROLES
  }
  if (value === 'users') return ['admin']
  if (value.startsWith('permission/roles') || value.startsWith('permission/manage')) {
    return ['admin']
  }
  if (value.startsWith('permission/approvals')) return ['admin', 'supervisor']
  if (value.endsWith('/approval')) return ['admin', 'supervisor', 'agent']
  // 知识库只读页面开放给 customer（后端 customer 角色具备 knowledge:read）
  if (value === 'knowledge' || value === 'knowledge/retrieval') {
    return [...STAFF_ROLES, 'customer']
  }
  // 客户可自助查看自己的订单/退款/投诉/工单
  if (
    ['orders', 'refunds', 'complaints', 'tickets'].some(
      (prefix) => value === prefix || value.startsWith(`${prefix}/`)
    )
  ) {
    if (value === 'tickets/board') return STAFF_ROLES
    return [...STAFF_ROLES, 'customer']
  }
  return STAFF_ROLES
}

for (const route of routes) {
  for (const child of route.children || []) {
    child.meta = { ...(child.meta || {}), roles: rolesForPath(child.path) }
  }
}

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 })
})

setupRouterGuard(router)

export default router
