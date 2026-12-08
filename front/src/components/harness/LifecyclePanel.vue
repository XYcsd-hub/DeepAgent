<template>
  <div class="panel card">
    <div class="card__head">
      <div class="card__title">
        生命周期
        <el-tag size="small" type="info" round>{{ records.length }} 个 Agent</el-tag>
      </div>
      <div class="flex-center">
        <span v-if="lastUpdated" class="text-muted text-small">更新于 {{ formatTime(lastUpdated) }}</span>
        <el-button text size="small" :loading="loading" @click="refresh">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <el-table v-if="records.length" :data="records" size="small" border row-key="agent_id">
        <el-table-column type="expand">
          <template #default="{ row }">
            <div class="lifecycle-history">
              <div v-if="historyOf(row).length" class="history-steps">
                <div v-for="(item, index) in historyOf(row)" :key="index" class="history-step">
                  <span class="history-step__dot"></span>
                  <div>
                    <StatusTag category="agent" :status="item.state || item.status" />
                    <span class="history-step__time">{{ formatDateTime(item.at || item.time || item.updated_at) }}</span>
                    <p v-if="item.detail" class="history-step__detail">{{ item.detail }}</p>
                  </div>
                </div>
              </div>
              <el-empty v-else description="暂无状态变更历史" :image-size="56" />
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="agent_id" label="Agent" min-width="150">
          <template #default="{ row }">
            <span class="mono">{{ row.agent_id || row.id || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="state" label="当前状态" width="120">
          <template #default="{ row }">
            <StatusTag category="agent" :status="row.state || row.status" />
          </template>
        </el-table-column>
        <el-table-column prop="previous" label="上一状态" width="120">
          <template #default="{ row }">
            <span class="text-muted">{{ row.previous || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="detail" label="说明" min-width="160">
          <template #default="{ row }">{{ row.detail || '—' }}</template>
        </el-table-column>
        <el-table-column prop="updated_at" label="更新时间" width="170">
          <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
        </el-table-column>
      </el-table>

      <el-empty v-else :description="error || '暂无生命周期记录（Agent 尚未注册）'" :image-size="80" />
    </div>
  </div>
</template>

<script setup>
/** Harness 生命周期面板：Agent 状态与变更历史。 */
import { computed, onMounted } from 'vue'
import { storeToRefs } from 'pinia'
import StatusTag from '@/components/common/StatusTag.vue'
import { useHarnessStore } from '@/stores/harness'
import { formatDateTime, formatTime, pickItems } from '@/utils/format'

const store = useHarnessStore()
const { lifecycle: data, lastUpdated } = storeToRefs(store)

const loading = computed(() => Boolean(store.loading.lifecycle))
const error = computed(() => store.errors.lifecycle)

const records = computed(() => {
  const value = data.value
  if (!value) return []
  const list = pickItems(value)
  if (list.length) return list
  // 兼容 {agents: {...}} / {agent_id: {...}} 两种快照结构
  const container = value.agents || value.records || value.lifecycles
  if (Array.isArray(container)) return container
  if (container && typeof container === 'object') return Object.values(container)
  return Object.entries(value)
    .filter(([, item]) => item && typeof item === 'object')
    .map(([key, item]) => ({ agent_id: key, ...item }))
})

function historyOf(row) {
  return Array.isArray(row?.history) ? row.history : []
}

async function refresh() {
  await store.load('lifecycle')
}

onMounted(refresh)
</script>

<style scoped>
.lifecycle-history {
  padding: 8px 20px 8px 48px;
}

.history-steps {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.history-step {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.history-step__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--cs-primary);
  margin-top: 6px;
  flex-shrink: 0;
}

.history-step__time {
  margin-left: 8px;
  font-size: 12px;
  color: var(--cs-text-muted);
}

.history-step__detail {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--cs-text-secondary);
}
</style>
