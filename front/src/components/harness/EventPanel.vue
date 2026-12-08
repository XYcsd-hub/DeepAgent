<template>
  <div class="panel card">
    <div class="card__head">
      <div class="card__title">
        事件流
        <el-tag size="small" type="info" round>最近 {{ events.length }} 条</el-tag>
      </div>
      <div class="flex-center">
        <el-select v-model="typeFilter" size="small" clearable placeholder="事件类型" style="width: 150px">
          <el-option v-for="(label, value) in EVENT_TYPE_LABEL" :key="value" :label="label" :value="value" />
        </el-select>
        <el-select v-model="limit" size="small" style="width: 100px">
          <el-option :value="20" label="20 条" />
          <el-option :value="50" label="50 条" />
          <el-option :value="100" label="100 条" />
        </el-select>
        <el-button text size="small" :loading="loading" @click="refresh">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="card__body card__body--flush">
      <el-table v-if="filtered.length" :data="filtered" size="small" border max-height="520">
        <el-table-column type="expand">
          <template #default="{ row }">
            <pre class="pre-box mono event-payload">{{ prettyJson(row.payload || row.data) }}</pre>
          </template>
        </el-table-column>
        <el-table-column prop="type" label="事件类型" width="150">
          <template #default="{ row }">
            <el-tag size="small" :type="typeTag(row.type)" round>
              {{ EVENT_TYPE_LABEL[row.type] || row.type || '未知' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="source" label="来源" width="130">
          <template #default="{ row }">
            <span class="mono text-muted">{{ row.source || 'system' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="correlation_id" label="关联 ID" min-width="170">
          <template #default="{ row }">
            <span class="mono">{{ row.correlation_id || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="session_id" label="会话 ID" min-width="150">
          <template #default="{ row }">
            <span class="mono text-muted">{{ row.session_id || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="timestamp" label="时间" width="170">
          <template #default="{ row }">{{ formatDateTime(row.timestamp || row.created_at) }}</template>
        </el-table-column>
      </el-table>

      <el-empty v-else :description="error || '暂无事件（尚未产生 Agent 运行事件）'" :image-size="80" />
    </div>
  </div>
</template>

<script setup>
/** Harness 事件面板：事件列表、类型过滤与 payload 展开。 */
import { computed, onMounted, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { useHarnessStore } from '@/stores/harness'
import { EVENT_TYPE_LABEL } from '@/utils/constants'
import { formatDateTime, pickItems, prettyJson } from '@/utils/format'

const store = useHarnessStore()
const { events: data } = storeToRefs(store)

const loading = computed(() => Boolean(store.loading.events))
const error = computed(() => store.errors.events)
const typeFilter = ref('')
const limit = ref(50)

const events = computed(() => {
  const value = data.value
  if (!value) return []
  const list = pickItems(value)
  if (list.length) return list
  if (Array.isArray(value.events)) return value.events
  return []
})

const filtered = computed(() => {
  const list = events.value.slice(0, limit.value)
  if (!typeFilter.value) return list
  return list.filter((item) => item.type === typeFilter.value)
})

function typeTag(type) {
  if (String(type).startsWith('task')) return 'primary'
  if (String(type).startsWith('tool')) return 'warning'
  if (String(type).startsWith('approval')) return 'danger'
  if (String(type).startsWith('agent')) return 'success'
  return 'info'
}

async function refresh() {
  await store.load('events')
}

watch(limit, refresh)
onMounted(refresh)
</script>

<style scoped>
.event-payload {
  margin: 8px 20px;
}
</style>
