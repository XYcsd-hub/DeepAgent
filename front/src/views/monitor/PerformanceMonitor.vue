<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">性能指标</h2>
        <p class="page__desc">任务与工具调用的成功率、平均耗时等运行时指标。</p>
      </div>
      <div class="page__actions">
        <el-button :loading="loading" @click="loadMetrics">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div class="stat-grid">
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">任务总数</span>
          <span class="stat-card__icon"><el-icon><List /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(metrics.taskTotal) }}</div>
        <div class="stat-card__hint">成功 {{ metrics.succeeded }} · 失败 {{ metrics.failed }}</div>
      </div>
      <div class="stat-card stat-card--success">
        <div class="stat-card__top">
          <span class="stat-card__label">任务成功率</span>
          <span class="stat-card__icon"><el-icon><CircleCheck /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ metrics.taskSuccessRate }}%</div>
        <div class="stat-card__hint">平均耗时 {{ formatDuration(metrics.avgTaskDuration) }}</div>
      </div>
      <div class="stat-card stat-card--warning">
        <div class="stat-card__top">
          <span class="stat-card__label">工具调用次数</span>
          <span class="stat-card__icon"><el-icon><Tools /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(metrics.toolCalls) }}</div>
        <div class="stat-card__hint">成功率 {{ metrics.toolSuccessRate }}%</div>
      </div>
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">事件总数</span>
          <span class="stat-card__icon"><el-icon><Connection /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(metrics.eventTotal) }}</div>
        <div class="stat-card__hint">平均工具耗时 {{ formatDuration(metrics.avgToolDuration) }}</div>
      </div>
    </div>

    <div class="perf-grid">
      <div class="card">
        <div class="card__head">
          <span class="card__title">关键指标</span>
        </div>
        <div class="card__body">
          <div v-for="item in gauges" :key="item.label" class="gauge">
            <div class="gauge__head">
              <span>{{ item.label }}</span>
              <span class="gauge__value">{{ item.text }}</span>
            </div>
            <el-progress
              :percentage="item.percent"
              :stroke-width="10"
              :color="item.color"
              :show-text="false"
            />
            <div class="gauge__hint text-muted text-small">{{ item.hint }}</div>
          </div>
          <el-empty v-if="!gauges.length" description="暂无性能指标数据" :image-size="70" />
        </div>
      </div>

      <div class="card">
        <div class="card__head">
          <span class="card__title">工具耗时排行</span>
          <span class="text-muted text-small">按调用次数/耗时</span>
        </div>
        <div class="card__body card__body--flush">
          <el-table v-if="toolRows.length" :data="toolRows" size="small">
            <el-table-column prop="name" label="工具" min-width="170">
              <template #default="{ row }">
                <span class="mono">{{ row.name }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="calls" label="调用次数" width="100" align="right" />
            <el-table-column prop="avg" label="平均耗时" width="110" align="right">
              <template #default="{ row }">{{ formatDuration(row.avgDuration) }}</template>
            </el-table-column>
            <el-table-column prop="successRate" label="成功率" width="150">
              <template #default="{ row }">
                <el-progress
                  :percentage="Number(row.successRate)"
                  :stroke-width="6"
                  :show-text="false"
                />
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="暂无工具调用统计" :image-size="70" />
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card__head">
        <span class="card__title">指标原始快照</span>
        <span class="text-muted text-small">/monitor/metrics</span>
      </div>
      <div class="card__body">
        <pre v-if="raw" class="pre-box mono">{{ prettyJson(raw) }}</pre>
        <el-empty v-else description="暂无指标数据" :image-size="70" />
      </div>
    </div>
  </div>
</template>

<script setup>
/** 性能监控：任务/工具成功率与耗时、工具排行、原始快照。 */
import { computed, onMounted, ref } from 'vue'
import { formatDuration, formatNumber, prettyJson } from '@/utils/format'

import * as monitorApi from '@/api/monitor'

const raw = ref(null)
const loading = ref(false)

const metrics = computed(() => {
  const value = raw.value || {}
  const tasks = value.tasks || {}
  const tools = value.tools || {}
  const events = value.events || {}
  const byStatus = tasks.by_status || {}

  const total = Number(tasks.total ?? 0)
  const succeeded = Number(byStatus.succeeded ?? 0)
  const failed = Number(byStatus.failed ?? 0)
  const finished = succeeded + failed

  const calls = Number(tools.total_calls ?? 0)
  const toolSucceeded = Number(tools.success ?? 0)
  const toolFailed = Number(tools.failure ?? 0)

  return {
    taskTotal: total,
    succeeded,
    failed,
    taskSuccessRate: tasks.success_rate !== undefined
      ? Math.round(Number(tasks.success_rate) * 100)
      : finished
        ? Math.round((succeeded / finished) * 100)
        : 0,
    avgTaskDuration: Number(tasks.avg_duration_ms ?? 0),
    toolCalls: calls,
    toolSuccessRate: calls ? Math.round((toolSucceeded / Math.max(toolSucceeded + toolFailed, 1)) * 100) : 0,
    avgToolDuration: Number(tools.avg_duration_ms ?? 0),
    eventTotal: Number(events.total ?? 0)
  }
})

const gauges = computed(() => {
  if (!raw.value) return []
  return [
    {
      label: '任务成功率',
      text: `${metrics.value.taskSuccessRate}%`,
      percent: metrics.value.taskSuccessRate,
      color: '#2fb344',
      hint: `${metrics.value.succeeded} 成功 / ${metrics.value.failed} 失败`
    },
    {
      label: '工具调用成功率',
      text: `${metrics.value.toolSuccessRate}%`,
      percent: metrics.value.toolSuccessRate,
      color: '#4f6ef7',
      hint: `共 ${metrics.value.toolCalls} 次调用`
    },
    {
      label: '平均任务耗时',
      text: formatDuration(metrics.value.avgTaskDuration),
      percent: Math.min(100, Math.round(metrics.value.avgTaskDuration / 100)),
      color: '#f5a623',
      hint: '进度条按 10s = 100% 归一化展示'
    }
  ]
})

const toolRows = computed(() => {
  const source = raw.value?.tools?.by_tool
  if (!source) return []
  const entries = Array.isArray(source)
    ? source.map((item) => [item.name || item.tool, item])
    : Object.entries(source)
  return entries.map(([name, item]) => {
    const calls = Number(item?.calls ?? 0)
    const success = Number(item?.success ?? 0)
    const failure = Number(item?.failure ?? 0)
    return {
      name: item?.name || item?.tool || name || '未知工具',
      calls,
      avgDuration: Number(item?.avg_ms ?? item?.avg_duration_ms ?? 0),
      successRate: calls ? Math.round((success / Math.max(success + failure, 1)) * 100) : 0
    }
  })
})

async function loadMetrics() {
  loading.value = true
  try {
    raw.value = await monitorApi.getMetrics()
  } catch {
    raw.value = null
  } finally {
    loading.value = false
  }
}

onMounted(loadMetrics)
</script>

<style scoped>
.perf-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  align-items: start;
}

.gauge {
  margin-bottom: 18px;
}

.gauge:last-child {
  margin-bottom: 0;
}

.gauge__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  color: var(--cs-text-secondary);
  margin-bottom: 6px;
}

.gauge__value {
  font-weight: 600;
  color: var(--cs-text);
}

.gauge__hint {
  margin-top: 4px;
}

@media (max-width: 1100px) {
  .perf-grid {
    grid-template-columns: 1fr;
  }
}
</style>
