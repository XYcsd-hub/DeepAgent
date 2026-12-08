<template>
  <div class="panel card">
    <div class="card__head">
      <div class="card__title">
        状态与检查点
        <el-tag size="small" type="info" round>{{ states.length }} 个状态</el-tag>
        <el-tag size="small" type="info" round>{{ checkpoints.length }} 个检查点</el-tag>
      </div>
      <div class="flex-center">
        <el-button text size="small" :loading="loading" @click="refresh">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <template v-if="states.length || checkpoints.length">
        <div v-if="states.length">
          <div class="detail-item__label mb-12">Agent 状态</div>
          <el-table :data="states" size="small" border>
            <el-table-column prop="agent_id" label="Agent" min-width="150">
              <template #default="{ row }">
                <span class="mono">{{ row.agent_id || row.id || '—' }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="session_id" label="会话" min-width="160">
              <template #default="{ row }">
                <span class="mono text-muted">{{ row.session_id || '—' }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="state" label="状态" width="110">
              <template #default="{ row }">
                <StatusTag category="agent" :status="row.state || row.status || 'ready'" />
              </template>
            </el-table-column>
            <el-table-column prop="updated_at" label="更新时间" width="170">
              <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
            </el-table-column>
            <el-table-column label="字段" min-width="180">
              <template #default="{ row }">
                <span class="mono text-muted">{{ Object.keys(row).slice(0, 5).join(', ') }}</span>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <div v-if="checkpoints.length" class="mt-16">
          <div class="detail-item__label mb-12">检查点列表</div>
          <el-table :data="checkpoints" size="small" border max-height="320">
            <el-table-column prop="checkpoint_id" label="检查点" min-width="180">
              <template #default="{ row }">
                <span class="mono">{{ row.checkpoint_id || row.id || '—' }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="agent_id" label="Agent" min-width="140">
              <template #default="{ row }">{{ row.agent_id || '—' }}</template>
            </el-table-column>
            <el-table-column prop="label" label="标签" min-width="140">
              <template #default="{ row }">{{ row.label || '—' }}</template>
            </el-table-column>
            <el-table-column prop="created_at" label="创建时间" width="170">
              <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
            </el-table-column>
          </el-table>
        </div>
      </template>

      <el-empty v-else :description="error || '暂无状态数据（尚未创建 Agent 状态）'" :image-size="80" />
    </div>
  </div>
</template>

<script setup>
/** Harness 状态面板：Agent 状态快照与检查点列表。 */
import { computed, onMounted } from 'vue'
import { storeToRefs } from 'pinia'
import StatusTag from '@/components/common/StatusTag.vue'
import { useHarnessStore } from '@/stores/harness'
import { formatDateTime, pickItems } from '@/utils/format'

const store = useHarnessStore()
const { state: data } = storeToRefs(store)

const loading = computed(() => Boolean(store.loading.state))
const error = computed(() => store.errors.state)

/** 后端结构：{snapshot: {count, states: [...], checkpoints: n}, checkpoints: [...]} */
const snapshot = computed(() => data.value?.snapshot || data.value || {})

const states = computed(() => {
  const value = data.value
  if (!value) return []
  const container = snapshot.value.states || data.value.states || data.value.agents
  if (Array.isArray(container)) return container
  if (container && typeof container === 'object') {
    return Object.entries(container).map(([key, item]) => ({ agent_id: key, ...(item || {}) }))
  }
  return pickItems(value)
})

const checkpoints = computed(() => {
  const value = data.value
  if (!value) return []
  if (Array.isArray(value.checkpoints)) return value.checkpoints
  return pickItems(value.checkpoints || snapshot.value.checkpoints)
})

async function refresh() {
  await store.load('state')
}

onMounted(refresh)
</script>
