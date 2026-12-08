<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">Harness 总览</h2>
        <p class="page__desc">
          Agent Harness 核心能力运行时：Runtime、生命周期、工具、权限、记忆、技能、事件与状态。
        </p>
      </div>
      <div class="page__actions">
        <span v-if="lastUpdated" class="text-muted text-small">
          更新于 {{ formatDateTime(lastUpdated) }}
        </span>
        <el-button :loading="loading" @click="loadAll">
          <el-icon><Refresh /></el-icon>全部刷新
        </el-button>
      </div>
    </div>

    <div class="stat-grid">
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">运行中任务</span>
          <span class="stat-card__icon"><el-icon><VideoPlay /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(runningTasks) }}</div>
        <div class="stat-card__hint">最大并发 {{ formatNumber(maxConcurrency) }}</div>
      </div>
      <div class="stat-card stat-card--success">
        <div class="stat-card__top">
          <span class="stat-card__label">注册工具</span>
          <span class="stat-card__icon"><el-icon><Tools /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(tools.length) }}</div>
        <div class="stat-card__hint">高风险 {{ highRiskTools }} 个</div>
      </div>
      <div class="stat-card stat-card--warning">
        <div class="stat-card__top">
          <span class="stat-card__label">可用技能</span>
          <span class="stat-card__icon"><el-icon><MagicStick /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(skills.length) }}</div>
        <div class="stat-card__hint">来自 app/skills/builtin</div>
      </div>
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">生命周期记录</span>
          <span class="stat-card__icon"><el-icon><Refresh /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(lifecycleRecords.length) }}</div>
        <div class="stat-card__hint">Agent 状态登记数</div>
      </div>
    </div>

    <div class="module-grid">
      <router-link
        v-for="module in MODULES"
        :key="module.path"
        :to="module.path"
        class="module-card card"
      >
        <div class="module-card__icon">
          <el-icon :size="20"><component :is="module.icon" /></el-icon>
        </div>
        <div class="module-card__main">
          <div class="module-card__title">{{ module.title }}</div>
          <div class="module-card__desc">{{ module.desc }}</div>
        </div>
        <el-icon class="module-card__arrow"><ArrowRight /></el-icon>
      </router-link>
    </div>

    <div class="harness-overview__grid">
      <div class="card">
        <div class="card__head">
          <span class="card__title">最近事件</span>
          <router-link to="/harness/events" class="text-small">查看全部 →</router-link>
        </div>
        <div class="card__body card__body--flush">
          <el-table v-if="recentEvents.length" :data="recentEvents" size="small">
            <el-table-column prop="type" label="类型" width="160">
              <template #default="{ row }">
                <el-tag size="small" type="info" round>{{ EVENT_TYPE_LABEL[row.type] || row.type }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="source" label="来源" width="120">
              <template #default="{ row }"><span class="mono text-muted">{{ row.source || 'system' }}</span></template>
            </el-table-column>
            <el-table-column prop="correlation_id" label="关联 ID" min-width="170">
              <template #default="{ row }"><span class="mono">{{ row.correlation_id || '—' }}</span></template>
            </el-table-column>
            <el-table-column prop="timestamp" label="时间" width="170">
              <template #default="{ row }">{{ formatDateTime(row.timestamp || row.created_at) }}</template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="暂无事件记录" :image-size="70" />
        </div>
      </div>

      <div class="card">
        <div class="card__head">
          <span class="card__title">Runtime 原始快照</span>
          <el-tag v-if="runtimeError" size="small" type="warning" round>{{ runtimeError }}</el-tag>
        </div>
        <div class="card__body">
          <pre v-if="runtime" class="pre-box mono">{{ prettyJson(runtime) }}</pre>
          <el-empty v-else description="Runtime 接口暂不可用（后端未启动或返回 404）" :image-size="70" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
/** Harness 总览：核心指标、模块入口、最近事件与 Runtime 快照。 */
import { computed, onMounted } from 'vue'
import { storeToRefs } from 'pinia'
import { useHarnessStore } from '@/stores/harness'
import { EVENT_TYPE_LABEL } from '@/utils/constants'
import { formatDateTime, formatNumber, pickItems, prettyJson } from '@/utils/format'

const store = useHarnessStore()
const { runtime, tools: toolsData, skills: skillsData, lifecycle: lifecycleData, events: eventsData, lastUpdated } =
  storeToRefs(store)

const MODULES = [
  { title: 'Runtime', desc: '运行任务与并发调度', path: '/harness/runtime', icon: 'VideoPlay' },
  { title: '生命周期', desc: 'Agent 状态流转记录', path: '/harness/lifecycle', icon: 'Refresh' },
  { title: '工具管理', desc: '注册工具与试运行', path: '/harness/tools', icon: 'Tools' },
  { title: '权限策略', desc: '角色权限快照', path: '/harness/permissions', icon: 'Key' },
  { title: '记忆管理', desc: '短期/长期记忆与画像', path: '/harness/memory', icon: 'Memo' },
  { title: '技能管理', desc: 'SKILL.md 技能目录', path: '/harness/skills', icon: 'MagicStick' },
  { title: '事件管理', desc: '事件流与 payload', path: '/harness/events', icon: 'Bell' },
  { title: '状态管理', desc: '状态快照与检查点', path: '/harness/state', icon: 'Files' }
]

const loading = computed(() =>
  ['overview', 'runtime', 'lifecycle', 'tools', 'skills', 'events'].some((key) => store.loading[key])
)

const runtimeError = computed(() => store.errors.runtime)

const runningTasks = computed(() => {
  const value = runtime.value || {}
  return Number(
    value.status?.running_tasks ?? value.snapshot?.scheduler?.running ?? value.running ?? 0
  )
})
const maxConcurrency = computed(() => {
  const value = runtime.value || {}
  return Number(
    value.status?.max_concurrency ??
      value.snapshot?.scheduler?.max_concurrency ??
      value.max_concurrency ??
      0
  )
})

const tools = computed(() => {
  const value = toolsData.value
  if (!value) return []
  const list = pickItems(value)
  if (list.length) return list
  return Array.isArray(value.tools) ? value.tools : []
})

const highRiskTools = computed(() => tools.value.filter((item) => item.risk_level === 'high').length)

const skills = computed(() => {
  const value = skillsData.value
  if (!value) return []
  const list = pickItems(value)
  if (list.length) return list
  return Array.isArray(value.skills) ? value.skills : []
})

const lifecycleRecords = computed(() => {
  const value = lifecycleData.value
  if (!value) return []
  const list = pickItems(value)
  if (list.length) return list
  const container = value.agents || value.records
  if (Array.isArray(container)) return container
  if (container && typeof container === 'object') return Object.values(container)
  return []
})

const recentEvents = computed(() => {
  const value = eventsData.value
  if (!value) return []
  const list = pickItems(value)
  const events = list.length ? list : Array.isArray(value.events) ? value.events : []
  return events.slice(0, 6)
})

async function loadAll() {
  await store.loadMany(['overview', 'runtime', 'lifecycle', 'tools', 'skills', 'events'])
}

onMounted(loadAll)
</script>

<style scoped>
.module-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 14px;
}

.module-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px;
  transition: transform 0.18s ease, box-shadow 0.18s ease;
}

.module-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--cs-shadow-hover);
}

.module-card__icon {
  width: 40px;
  height: 40px;
  border-radius: 11px;
  background: var(--cs-primary-soft);
  color: var(--cs-primary);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.module-card__main {
  flex: 1;
  min-width: 0;
}

.module-card__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--cs-text);
}

.module-card__desc {
  margin-top: 2px;
  font-size: 12px;
  color: var(--cs-text-muted);
}

.module-card__arrow {
  color: var(--cs-text-muted);
  font-size: 13px;
}

.harness-overview__grid {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

@media (max-width: 1100px) {
  .harness-overview__grid {
    grid-template-columns: 1fr;
  }
}
</style>
