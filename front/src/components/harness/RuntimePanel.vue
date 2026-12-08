<template>
  <div class="panel card">
    <div class="card__head">
      <div class="card__title">
        Runtime 运行时
        <el-tag v-if="runtimeState" size="small" :type="runtimeState === 'running' ? 'primary' : 'success'" round>
          {{ runtimeState }}
        </el-tag>
      </div>
      <div class="flex-center">
        <span v-if="lastUpdated" class="text-muted text-small">
          更新于 {{ formatTime(lastUpdated) }}
        </span>
        <el-button text size="small" :loading="loading" @click="refresh">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <template v-if="data">
        <div class="runtime-stats">
          <div class="runtime-stat">
            <span class="runtime-stat__value">{{ formatNumber(statusInfo.running_tasks ?? statusInfo.running ?? 0) }}</span>
            <span class="runtime-stat__label">运行中任务</span>
          </div>
          <div class="runtime-stat">
            <span class="runtime-stat__value">{{ formatNumber(statusInfo.pending_tasks ?? statusInfo.pending ?? 0) }}</span>
            <span class="runtime-stat__label">排队任务</span>
          </div>
          <div class="runtime-stat">
            <span class="runtime-stat__value">{{ formatNumber(statusInfo.max_concurrency ?? 0) }}</span>
            <span class="runtime-stat__label">最大并发</span>
          </div>
          <div class="runtime-stat">
            <span class="runtime-stat__value">{{ llmText }}</span>
            <span class="runtime-stat__label">LLM 状态</span>
          </div>
        </div>

        <div class="detail-grid mt-16">
          <div class="detail-item">
            <div class="detail-item__label">执行器</div>
            <div class="detail-item__value">{{ statusInfo.runner || 'agent_runner' }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">提供方 / 模型</div>
            <div class="detail-item__value">
              {{ statusInfo.provider || llmSnapshot.provider || '—' }} /
              {{ statusInfo.model || llmSnapshot.model || '—' }}
            </div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">已注册工具</div>
            <div class="detail-item__value">{{ formatNumber(statusInfo.tools ?? 0) }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">可用技能</div>
            <div class="detail-item__value">{{ formatNumber(statusInfo.skills ?? 0) }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">运行时长</div>
            <div class="detail-item__value">{{ uptimeText }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">启动时间</div>
            <div class="detail-item__value">{{ formatDateTime(statusInfo.started_at) }}</div>
          </div>
        </div>

        <div v-if="taskRows.length" class="mt-16">
          <div class="detail-item__label mb-12">调度器最近任务（TaskScheduler）</div>
          <el-table :data="taskRows" size="small" border max-height="300">
            <el-table-column prop="task_no" label="任务号" min-width="160">
              <template #default="{ row }">
                <span class="mono">{{ row.task_no || row.id || '—' }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="agent_name" label="Agent" min-width="120">
              <template #default="{ row }">{{ row.agent_name || row.agent || '—' }}</template>
            </el-table-column>
            <el-table-column prop="status" label="状态" width="110">
              <template #default="{ row }">
                <StatusTag category="task" :status="row.status || 'running'" />
              </template>
            </el-table-column>
            <el-table-column prop="started_at" label="开始时间" width="170">
              <template #default="{ row }">{{ formatDateTime(row.started_at || row.created_at) }}</template>
            </el-table-column>
          </el-table>
        </div>

        <el-empty v-else description="当前没有正在执行的调度任务" :image-size="72" />
      </template>

      <el-empty v-else :description="error || '暂无 Runtime 数据'" :image-size="80" />
    </div>
  </div>
</template>

<script setup>
/** Harness Runtime 面板：运行任务数、并发上限、LLM 状态与调度明细。 */
import { computed, onMounted } from 'vue'
import { storeToRefs } from 'pinia'
import StatusTag from '@/components/common/StatusTag.vue'
import { useHarnessStore } from '@/stores/harness'
import {
  formatDateTime,
  formatDuration,
  formatNumber,
  formatTime,
  pickItems
} from '@/utils/format'

const store = useHarnessStore()
const { runtime: data, lastUpdated } = storeToRefs(store)

const loading = computed(() => Boolean(store.loading.runtime))
const error = computed(() => store.errors.runtime)

/** 后端结构：{status: {...}, snapshot: {runtime, scheduler, llm, ...}} */
const statusInfo = computed(() => data.value?.status || data.value || {})
const snapshot = computed(() => data.value?.snapshot || {})

const runtimeState = computed(() => {
  const value = statusInfo.value.status
  if (value) return value
  return Number(statusInfo.value.running_tasks || 0) > 0 ? 'running' : 'ready'
})

const llmSnapshot = computed(() => snapshot.value.llm || {})

const llmText = computed(() => {
  if (llmSnapshot.value.available === false) return '不可用'
  if (statusInfo.value.provider || llmSnapshot.value.provider) {
    return statusInfo.value.provider || llmSnapshot.value.provider
  }
  return '正常'
})

const uptimeText = computed(() => {
  const seconds = Number(statusInfo.value.uptime_seconds || 0)
  if (!seconds) return '—'
  return formatDuration(seconds * 1000)
})

const taskRows = computed(() => pickItems(snapshot.value.scheduler?.tasks))

async function refresh() {
  await store.load('runtime')
}

onMounted(refresh)
</script>

<style scoped>
.runtime-stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px;
}

.runtime-stat {
  padding: 14px 16px;
  border-radius: var(--cs-radius-sm);
  background: #f7f9ff;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.runtime-stat__value {
  font-size: 22px;
  font-weight: 700;
  color: var(--cs-text);
  font-variant-numeric: tabular-nums;
}

.runtime-stat__label {
  font-size: 12px;
  color: var(--cs-text-muted);
}
</style>
