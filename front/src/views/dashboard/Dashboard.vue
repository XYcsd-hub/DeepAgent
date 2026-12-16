<template>
  <div class="page dashboard">
    <div class="page__head">
      <div>
        <h2 class="page__title">工作台</h2>
        <p class="page__desc">
          {{ greeting }}，这里是今日业务概览{{ isStaff ? '与 Agent 运行状态' : '' }}（数据来自实时接口）。
        </p>
      </div>
      <div class="page__actions">
        <el-button :loading="loading" @click="loadAll">
          <el-icon><Refresh /></el-icon>刷新数据
        </el-button>
        <el-button type="primary" @click="router.push('/chat')">
          <el-icon><ChatDotRound /></el-icon>开始接待
        </el-button>
      </div>
    </div>

    <!-- 4 个核心统计卡片 -->
    <div class="stat-grid">
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">今日工单</span>
          <span class="stat-card__icon"><el-icon><Tickets /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(stats.todayTickets) }}</div>
        <div class="stat-card__hint">待处理 {{ stats.openTickets }} 个</div>
      </div>

      <div class="stat-card stat-card--warning">
        <div class="stat-card__top">
          <span class="stat-card__label">待处理退款</span>
          <span class="stat-card__icon"><el-icon><Money /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(stats.pendingRefunds) }}</div>
        <div class="stat-card__hint">
          <router-link v-if="isStaff" to="/permission/approvals">前往审批中心 →</router-link>
          <router-link v-else to="/refunds">查看我的退款 →</router-link>
        </div>
      </div>

      <div v-if="isStaff" class="stat-card stat-card--success">
        <div class="stat-card__top">
          <span class="stat-card__label">运行中任务</span>
          <span class="stat-card__icon"><el-icon><VideoPlay /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(stats.runningTasks) }}</div>
        <div class="stat-card__hint">排队 {{ stats.pendingTasks }} 个</div>
      </div>

      <div v-if="isStaff" class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">在线 Agent</span>
          <span class="stat-card__icon"><el-icon><Cpu /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(stats.onlineAgents) }}</div>
        <div class="stat-card__hint">已启用配置 {{ stats.totalAgents }} 个</div>
      </div>
    </div>

    <div class="dashboard__grid">
      <!-- 最近工单 -->
      <div class="card dashboard__recent">
        <div class="card__head">
          <span class="card__title">最近工单</span>
          <el-button text size="small" @click="router.push('/tickets')">
            查看全部<el-icon><ArrowRight /></el-icon>
          </el-button>
        </div>
        <div v-loading="loading" class="card__body card__body--flush">
          <el-table v-if="recentTickets.length" :data="recentTickets" size="small">
            <el-table-column prop="ticket_no" label="工单号" min-width="150">
              <template #default="{ row }">
                <router-link :to="`/tickets/${row.id}`" class="mono">{{ row.ticket_no || `#${row.id}` }}</router-link>
              </template>
            </el-table-column>
            <el-table-column prop="title" label="标题" min-width="200">
              <template #default="{ row }">{{ truncate(row.title, 24) }}</template>
            </el-table-column>
            <el-table-column prop="priority" label="优先级" width="90" align="center">
              <template #default="{ row }">
                <StatusTag category="priority" :status="row.priority" />
              </template>
            </el-table-column>
            <el-table-column prop="status" label="状态" width="110" align="center">
              <template #default="{ row }">
                <StatusTag category="ticket" :status="row.status" />
              </template>
            </el-table-column>
            <el-table-column prop="created_at" label="创建时间" width="160">
              <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="暂无工单数据" :image-size="80" />
        </div>
      </div>

      <div class="dashboard__side">
        <!-- 工单状态分布（CSS 进度条） -->
        <div class="card">
          <div class="card__head">
            <span class="card__title">工单状态分布</span>
            <el-tag size="small" type="info" round>共 {{ ticketTotal }} 个</el-tag>
          </div>
          <div class="card__body">
            <div v-if="distribution.length" class="dist-list">
              <div v-for="item in distribution" :key="item.status" class="dist-row">
                <div class="dist-row__head">
                  <span>{{ item.label }}</span>
                  <span class="text-muted text-small">{{ item.count }} · {{ item.percent }}%</span>
                </div>
                <div class="dist-row__bar">
                  <span :style="{ width: `${item.percent}%`, background: item.color }"></span>
                </div>
              </div>
            </div>
            <el-empty v-else description="暂无统计数据" :image-size="66" />
          </div>
        </div>

        <!-- 系统依赖健康 -->
        <div class="card">
          <div class="card__head">
            <span class="card__title">系统依赖健康</span>
            <el-tag size="small" :type="healthTag" round>{{ healthLabel }}</el-tag>
          </div>
          <div class="card__body">
            <div v-if="components.length" class="health-list">
              <div v-for="item in components" :key="item.name" class="health-row">
                <span class="dot" :class="item.healthy === false ? 'dot--danger' : ''"></span>
                <span class="health-row__name">{{ item.name }}</span>
                <span class="health-row__detail text-muted text-small">
                  {{ item.detail || (item.healthy === false ? '不可用' : '正常') }}
                </span>
              </div>
            </div>
            <el-empty v-else description="无法获取健康检查（后端未启动或接口未实现）" :image-size="66" />
            <div v-if="healthUpdatedAt" class="health-time text-muted text-small">
              检查时间：{{ formatDateTime(healthUpdatedAt) }}
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 快捷入口 -->
    <div class="card">
      <div class="card__head">
        <span class="card__title">快捷入口</span>
      </div>
      <div class="card__body quick-links">
        <button
          v-for="link in quickLinks"
          :key="link.path"
          class="quick-link"
          @click="router.push(link.path)"
        >
          <el-icon :size="18"><component :is="link.icon" /></el-icon>
          <span>{{ link.title }}</span>
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 系统首页：核心统计、最近工单、状态分布、依赖健康与快捷入口。 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import StatusTag from '@/components/common/StatusTag.vue'
import * as ticketApi from '@/api/ticket'
import * as refundApi from '@/api/refund'
import * as taskApi from '@/api/task'
import * as agentApi from '@/api/agent'
import * as monitorApi from '@/api/monitor'
import { usePermission } from '@/composables/usePermission'
import { TICKET_STATUS } from '@/utils/constants'
import {
  formatDateTime,
  formatNumber,
  formatStatus,
  pickItems,
  truncate
} from '@/utils/format'

const router = useRouter()
const { roles, isStaff } = usePermission()

const QUICK_LINKS = [
  { title: '智能客服会话', path: '/chat', icon: 'ChatDotRound' },
  { title: '工单看板', path: '/tickets/board', icon: 'Grid' },
  { title: '退款审批', path: '/refunds', icon: 'Money' },
  { title: 'Harness 总览', path: '/harness', icon: 'DataLine' },
  { title: '知识库文档', path: '/knowledge/documents', icon: 'Document' },
  { title: '事件追踪', path: '/monitor/events', icon: 'Connection' }
]

/** 仅展示当前角色可访问的快捷入口（依据路由 meta.roles） */
const quickLinks = computed(() =>
  QUICK_LINKS.filter((link) => {
    const required = router.resolve(link.path).meta?.roles
    if (!Array.isArray(required) || !required.length) return true
    return required.some((item) => roles.value.includes(item))
  })
)

const loading = ref(false)
const stats = reactive({
  todayTickets: 0,
  openTickets: 0,
  pendingRefunds: 0,
  runningTasks: 0,
  pendingTasks: 0,
  onlineAgents: 0,
  totalAgents: 0
})
const recentTickets = ref([])
const allTickets = ref([])
const ticketStats = ref({})
const health = ref(null)
const healthUpdatedAt = ref('')

const greeting = computed(() => {
  const hour = new Date().getHours()
  if (hour < 6) return '凌晨好'
  if (hour < 12) return '上午好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
})

const components = computed(() => {
  const list = health.value?.components
  return Array.isArray(list) ? list : []
})

const healthTag = computed(() => {
  if (!health.value) return 'info'
  const status = String(health.value.status || '')
  if (['ok', 'healthy', 'ready', 'up'].includes(status) && components.value.every((item) => item.healthy !== false)) {
    return 'success'
  }
  return 'danger'
})

const healthLabel = computed(() => {
  if (!health.value) return '未检测'
  return healthTag.value === 'success' ? '全部正常' : '存在异常'
})

const ticketTotal = computed(() => {
  const total = ticketStats.value?.total
  if (Number.isFinite(Number(total))) return Number(total)
  return allTickets.value.length
})

/** 状态分布：优先用统计接口，其次用列表聚合 */
const distribution = computed(() => {
  const counts = {}
  const byStatus = ticketStats.value?.by_status || ticketStats.value?.status_distribution
  if (byStatus && typeof byStatus === 'object' && !Array.isArray(byStatus)) {
    Object.entries(byStatus).forEach(([status, value]) => {
      const count = typeof value === 'object' ? Number(value.count || 0) : Number(value || 0)
      if (count > 0) counts[status] = count
    })
  }
  if (!Object.keys(counts).length) {
    allTickets.value.forEach((ticket) => {
      const status = ticket.status || 'open'
      counts[status] = (counts[status] || 0) + 1
    })
  }
  const total = Object.values(counts).reduce((sum, value) => sum + value, 0) || 1
  const colors = ['#4f6ef7', '#f5a623', '#2fb344', '#8a93a8', '#f04438', '#60c8ff']
  return Object.entries(counts).map(([status, count], index) => ({
    status,
    label: formatStatus('ticket', status),
    count,
    percent: Math.round((count / total) * 100),
    color: colors[index % colors.length]
  }))
})

const openTicketStatuses = Object.entries(TICKET_STATUS)
  .filter(([key]) => ['open', 'assigned', 'in_progress', 'pending_customer'].includes(key))
  .map(([key]) => key)

async function loadAll() {
  loading.value = true
  try {
    const requests = {
      ticketStats: ticketApi.getTicketStats(),
      refunds: refundApi.listRefunds({ status: 'pending', page: 1, page_size: 1 }),
      recentTickets: ticketApi.listTickets({ page: 1, page_size: 6 }),
      allTickets: ticketApi.listTickets({ page: 1, page_size: 100 }),
      health: monitorApi.getHealthReady()
    }
    // 员工专属接口：customer 角色不请求，避免无权限 403 提示
    if (isStaff.value) {
      requests.taskStats = taskApi.getTaskStats()
      requests.agents = agentApi.listAgents({ page: 1, page_size: 100 })
    }
    const entries = Object.entries(requests)
    const settled = await Promise.allSettled(entries.map(([, request]) => request))
    const results = Object.fromEntries(
      entries.map(([key], index) => [key, settled[index]])
    )
    const valueOf = (key) =>
      results[key]?.status === 'fulfilled' ? results[key].value : null

    // 工单统计（后端 TicketStatsOut：total/by_status/today_created/open_count/...）
    const ticketStatsValue = valueOf('ticketStats')
    if (ticketStatsValue) {
      ticketStats.value = ticketStatsValue
      stats.todayTickets = Number(
        ticketStatsValue.today_created ?? ticketStatsValue.today ?? ticketStatsValue.total ?? 0
      )
      stats.openTickets = Number(ticketStatsValue.open_count ?? ticketStatsValue.open ?? 0)
    }

    // 待处理退款
    const refundsValue = valueOf('refunds')
    if (refundsValue) {
      stats.pendingRefunds = Number(refundsValue?.total ?? pickItems(refundsValue).length ?? 0)
    }

    // 任务统计（仅员工）
    const taskStatsValue = valueOf('taskStats') || {}
    stats.runningTasks = Number(taskStatsValue.running ?? taskStatsValue.running_tasks ?? 0)
    stats.pendingTasks = Number(taskStatsValue.pending ?? taskStatsValue.pending_tasks ?? 0)

    // Agent 列表（仅员工）
    const agentsValue = valueOf('agents')
    if (agentsValue) {
      const agents = pickItems(agentsValue)
      stats.totalAgents = agents.length
      stats.onlineAgents = agents.filter((item) => item.is_enabled !== false).length
    }

    const recentValue = valueOf('recentTickets')
    if (recentValue) recentTickets.value = pickItems(recentValue)
    const allValue = valueOf('allTickets')
    if (allValue) allTickets.value = pickItems(allValue)

    // 健康检查
    const healthValue = valueOf('health')
    if (healthValue) {
      health.value = healthValue
      healthUpdatedAt.value = healthValue.timestamp || new Date().toISOString()
    } else {
      health.value = null
    }

    // 工单统计缺失时，用列表补齐今日/待处理
    if (!stats.todayTickets && allTickets.value.length) {
      const today = new Date().toDateString()
      stats.todayTickets = allTickets.value.filter(
        (item) => new Date(item.created_at).toDateString() === today
      ).length
    }
    if (!stats.openTickets) {
      stats.openTickets = allTickets.value.filter((item) =>
        openTicketStatuses.includes(item.status)
      ).length
    }
  } finally {
    loading.value = false
  }
}

onMounted(loadAll)
</script>

<style scoped>
.dashboard__grid {
  display: grid;
  grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
  gap: 16px;
}

.dashboard__side {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.dist-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.dist-row__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12.5px;
  color: var(--cs-text-secondary);
  margin-bottom: 5px;
}

.dist-row__bar {
  height: 8px;
  border-radius: 999px;
  background: #eef1f8;
  overflow: hidden;
}

.dist-row__bar span {
  display: block;
  height: 100%;
  border-radius: 999px;
  transition: width 0.4s ease;
}

.health-list {
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.health-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
}

.health-row__name {
  color: var(--cs-text);
  min-width: 96px;
}

.health-row__detail {
  flex: 1;
  text-align: right;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.health-time {
  margin-top: 10px;
  text-align: right;
}

.quick-links {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
  gap: 12px;
}

.quick-link {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-radius: var(--cs-radius-sm);
  border: 1px solid var(--cs-border);
  background: #fbfcff;
  color: var(--cs-text-secondary);
  font-size: 13px;
  cursor: pointer;
  transition: all 0.16s ease;
  font-family: inherit;
}

.quick-link:hover {
  border-color: var(--cs-primary);
  color: var(--cs-primary);
  background: #f4f7ff;
  transform: translateY(-1px);
}

@media (max-width: 1100px) {
  .dashboard__grid {
    grid-template-columns: 1fr;
  }
}
</style>
