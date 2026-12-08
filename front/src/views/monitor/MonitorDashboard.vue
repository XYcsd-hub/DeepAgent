<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">监控总览</h2>
        <p class="page__desc">
          Agent 任务、工具调用、事件与系统依赖的统一监控视图。
        </p>
      </div>
      <div class="page__actions">
        <el-button :loading="loading" @click="loadAll">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
        <el-button @click="router.push('/monitor/performance')">
          <el-icon><TrendCharts /></el-icon>性能指标
        </el-button>
      </div>
    </div>

    <div class="stat-grid">
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">运行中任务</span>
          <span class="stat-card__icon"><el-icon><List /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(metrics.running) }}</div>
        <div class="stat-card__hint">累计任务 {{ formatNumber(metrics.taskTotal) }}</div>
      </div>
      <div class="stat-card stat-card--success">
        <div class="stat-card__top">
          <span class="stat-card__label">任务成功率</span>
          <span class="stat-card__icon"><el-icon><CircleCheck /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ metrics.successRate }}</div>
        <div class="stat-card__hint">完成任务 / 总任务</div>
      </div>
      <div class="stat-card stat-card--warning">
        <div class="stat-card__top">
          <span class="stat-card__label">工具调用</span>
          <span class="stat-card__icon"><el-icon><Tools /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(metrics.toolCalls) }}</div>
        <div class="stat-card__hint">注册工具 {{ formatNumber(toolTotal) }} 个 · 平均 {{ metrics.avgToolDuration }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">事件总数</span>
          <span class="stat-card__icon"><el-icon><Connection /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(metrics.eventTotal) }}</div>
        <div class="stat-card__hint">事件类型 {{ typeStats.length }} 种</div>
      </div>
    </div>

    <div class="monitor-grid">
      <div class="card">
        <div class="card__head">
          <span class="card__title">任务状态分布</span>
          <span class="text-muted text-small">来自 /monitor/overview</span>
        </div>
        <div class="card__body">
          <div v-if="taskDistribution.length" class="dist-list">
            <div v-for="item in taskDistribution" :key="item.key" class="dist-row">
              <div class="dist-row__head">
                <span>{{ item.label }}</span>
                <span class="text-muted text-small">{{ item.count }}</span>
              </div>
              <div class="dist-row__bar">
                <span :style="{ width: `${item.percent}%`, background: item.color }"></span>
              </div>
            </div>
          </div>
          <el-empty v-else description="暂无任务统计数据" :image-size="70" />
        </div>
      </div>

      <div class="card">
        <div class="card__head">
          <span class="card__title">依赖健康</span>
          <el-tag size="small" :type="healthTag" round>{{ healthLabel }}</el-tag>
        </div>
        <div class="card__body">
          <div v-if="components.length" class="health-list">
            <div v-for="item in components" :key="item.name" class="health-row">
              <span class="dot" :class="item.healthy === false ? 'dot--danger' : ''"></span>
              <span class="health-row__name">{{ item.name }}</span>
              <span class="text-muted text-small health-row__detail">
                {{ item.detail || (item.healthy === false ? '不可用' : '正常') }}
              </span>
            </div>
          </div>
          <el-empty v-else description="健康检查不可用（后端未启动或接口未实现）" :image-size="70" />
        </div>
      </div>

      <div class="card">
        <div class="card__head">
          <span class="card__title">事件类型 Top</span>
          <router-link to="/monitor/events" class="text-small">事件追踪 →</router-link>
        </div>
        <div class="card__body">
          <div v-if="typeStats.length" class="dist-list">
            <div v-for="(item, index) in typeStats" :key="item.key" class="dist-row">
              <div class="dist-row__head">
                <span>{{ EVENT_TYPE_LABEL[item.key] || item.key }}</span>
                <span class="text-muted text-small">{{ item.count }}</span>
              </div>
              <div class="dist-row__bar">
                <span :style="{ width: `${item.percent}%`, background: BAR_COLORS[index % BAR_COLORS.length] }"></span>
              </div>
            </div>
          </div>
          <el-empty v-else description="暂无事件统计" :image-size="70" />
        </div>
      </div>

      <div class="card">
        <div class="card__head">
          <span class="card__title">最近事件</span>
          <router-link to="/monitor/events" class="text-small">查看全部 →</router-link>
        </div>
        <div class="card__body card__body--flush">
          <el-table v-if="recentEvents.length" :data="recentEvents" size="small">
            <el-table-column prop="type" label="类型" width="150">
              <template #default="{ row }">
                <el-tag size="small" type="info" round>
                  {{ EVENT_TYPE_LABEL[row.type] || row.type }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="correlation_id" label="关联 ID" min-width="160">
              <template #default="{ row }">
                <span class="mono">{{ row.correlation_id || '—' }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="timestamp" label="时间" width="165">
              <template #default="{ row }">{{ formatDateTime(row.timestamp || row.created_at) }}</template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="暂无事件记录" :image-size="70" />
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card__head">
        <span class="card__title">原始监控概览</span>
        <span class="text-muted text-small">/monitor/overview</span>
      </div>
      <div class="card__body">
        <pre v-if="overview" class="pre-box mono">{{ prettyJson(overview) }}</pre>
        <el-empty v-else description="暂无概览数据" :image-size="70" />
      </div>
    </div>
  </div>
</template>

<script setup>
/** 监控总览：任务/工具/事件指标、依赖健康与最近事件。 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as monitorApi from '@/api/monitor'
import { EVENT_TYPE_LABEL } from '@/utils/constants'
import {
  formatDateTime,
  formatDuration,
  formatNumber,
  pickItems,
  prettyJson
} from '@/utils/format'

const router = useRouter()

const BAR_COLORS = ['#4f6ef7', '#f5a623', '#2fb344', '#60c8ff', '#8a93a8', '#f04438']
const TASK_LABELS = { running: '运行中', pending: '排队中', succeeded: '已完成', failed: '失败', cancelled: '已取消', waiting_approval: '待审批' }

const loading = ref(false)
const overview = ref(null)
const metricsData = ref(null)
const health = ref(null)
const events = ref([])

const components = computed(() => (Array.isArray(health.value?.components) ? health.value.components : []))

/** 已注册工具数量（/monitor/overview tools.total） */
const toolTotal = computed(() => Number(overview.value?.tools?.total ?? 0))

const healthTag = computed(() => {
  if (!health.value) return 'info'
  const ok = ['ok', 'healthy', 'ready', 'up'].includes(String(health.value.status || ''))
  return ok && components.value.every((item) => item.healthy !== false) ? 'success' : 'danger'
})

const healthLabel = computed(() => {
  if (!health.value) return '未检测'
  return healthTag.value === 'success' ? '全部正常' : '存在异常'
})

const metrics = computed(() => {
  const overviewValue = overview.value || {}
  const metricsValue = metricsData.value || {}
  const tasks = metricsValue.tasks || overviewValue.tasks || {}
  const tools = metricsValue.tools || overviewValue.tools || {}
  const eventsValue = metricsValue.events || overviewValue.events || {}
  const byStatus = tasks.by_status || {}

  const taskTotal = Number(tasks.total ?? 0)
  const succeeded = Number(byStatus.succeeded ?? 0)
  const failed = Number(byStatus.failed ?? 0)
  const finished = succeeded + failed
  const successRate = tasks.success_rate !== undefined
    ? Math.round(Number(tasks.success_rate) * 100)
    : finished
      ? Math.round((succeeded / finished) * 100)
      : 0

  return {
    running: Number(byStatus.running ?? tasks.running ?? 0),
    taskTotal,
    successRate: finished || tasks.success_rate ? `${successRate}%` : '—',
    toolCalls: Number(tools.total_calls ?? tools.calls ?? tools.total ?? 0),
    avgToolDuration: formatDuration(Number(tools.avg_duration_ms ?? tasks.avg_duration_ms ?? 0)),
    eventTotal: Number(eventsValue.total ?? 0)
  }
})

const taskDistribution = computed(() => {
  const source = overview.value?.tasks?.by_status || overview.value?.tasks || {}
  const entries = Object.entries(source).filter(([, value]) => typeof value === 'number')
  const total = entries.reduce((sum, [, value]) => sum + value, 0) || 1
  return entries.map(([key, count], index) => ({
    key,
    label: TASK_LABELS[key] || key,
    count,
    percent: Math.round((count / total) * 100),
    color: BAR_COLORS[index % BAR_COLORS.length]
  }))
})

const typeStats = computed(() => {
  const byType =
    metricsData.value?.events?.by_type ||
    overview.value?.events?.by_type ||
    overview.value?.event_types ||
    {}
  const entries = Object.entries(byType).filter(([, value]) => typeof value === 'number')
  const sorted = entries.sort((a, b) => b[1] - a[1]).slice(0, 6)
  const total = sorted.reduce((sum, [, value]) => sum + value, 0) || 1
  return sorted.map(([key, count]) => ({
    key,
    count,
    percent: Math.round((count / total) * 100)
  }))
})

const recentEvents = computed(() => pickItems(events.value).slice(0, 8))

async function loadAll() {
  loading.value = true
  try {
    const results = await Promise.allSettled([
      monitorApi.getOverview(),
      monitorApi.getMetrics(),
      monitorApi.getHealthReady(),
      monitorApi.getEvents({ limit: 20 })
    ])
    const [overviewRes, metricsRes, healthRes, eventsRes] = results
    overview.value = overviewRes.status === 'fulfilled' ? overviewRes.value : null
    metricsData.value = metricsRes.status === 'fulfilled' ? metricsRes.value : null
    health.value = healthRes.status === 'fulfilled' ? healthRes.value : null
    events.value = eventsRes.status === 'fulfilled' ? eventsRes.value : null
  } finally {
    loading.value = false
  }
}

onMounted(loadAll)
</script>

<style scoped>
.monitor-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  align-items: start;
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
  min-width: 96px;
}

.health-row__detail {
  flex: 1;
  text-align: right;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (max-width: 1100px) {
  .monitor-grid {
    grid-template-columns: 1fr;
  }
}
</style>
