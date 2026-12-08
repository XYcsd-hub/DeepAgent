<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">事件追踪</h2>
        <p class="page__desc">
          按 <code class="mono">correlation_id</code> 串联一次任务的全部事件，复现 Agent 执行链路。
        </p>
      </div>
      <div class="page__actions">
        <el-button :loading="loading" @click="loadEvents">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div class="card">
      <div class="card__body">
        <el-form inline @submit.prevent>
          <el-form-item label="关联 ID">
            <el-input
              v-model="correlationId"
              placeholder="correlation_id / task_no"
              clearable
              style="width: 240px"
              @keyup.enter="loadEvents"
            />
          </el-form-item>
          <el-form-item label="事件类型">
            <el-select v-model="eventType" clearable placeholder="全部类型" style="width: 180px">
              <el-option
                v-for="(label, value) in EVENT_TYPE_LABEL"
                :key="value"
                :label="label"
                :value="value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="条数">
            <el-select v-model="limit" style="width: 110px" @change="loadEvents">
              <el-option :value="50" label="50 条" />
              <el-option :value="100" label="100 条" />
              <el-option :value="200" label="200 条" />
            </el-select>
          </el-form-item>          <el-form-item>
            <el-button type="primary" :loading="loading" @click="loadEvents">
              <el-icon><Search /></el-icon>查询
            </el-button>
            <el-button @click="reset">重置</el-button>
          </el-form-item>
        </el-form>

        <div class="trace-summary">
          <el-tag size="small" type="info" round>共 {{ events.length }} 条事件</el-tag>
          <el-tag size="small" type="primary" round>{{ correlationCount }} 个关联链路</el-tag>
          <span class="text-muted text-small">数据来源：/events 与 /monitor/events</span>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card__body card__body--flush">
        <el-table
          v-if="events.length"
          v-loading="loading"
          :data="events"
          size="small"
          border
          max-height="620"
          row-key="id"
        >
          <el-table-column type="expand">
            <template #default="{ row }">
              <pre class="pre-box mono trace-payload">{{ prettyJson(row.payload || row.data) }}</pre>
            </template>
          </el-table-column>
          <el-table-column prop="type" label="事件类型" width="160">
            <template #default="{ row }">
              <el-tag size="small" :type="typeTag(row.type)" round>
                {{ EVENT_TYPE_LABEL[row.type || row.event_type] || row.type || row.event_type }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="source" label="来源" width="120">
            <template #default="{ row }">
              <span class="mono text-muted">{{ row.source || 'system' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="correlation_id" label="关联 ID" min-width="190">
            <template #default="{ row }">
              <span class="mono">{{ row.correlation_id || '—' }}</span>
              <el-button
                v-if="row.correlation_id"
                text
                size="small"
                @click="filterByCorrelation(row.correlation_id)"
              >
                过滤
              </el-button>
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

        <el-empty v-else :description="error || '暂无事件，先发起一次客服对话后再来追踪'" :image-size="86" />
      </div>
    </div>
  </div>
</template>

<script setup>
/** 事件追踪：按关联 ID / 类型过滤，展开 payload 查看详情。 */
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import * as eventApi from '@/api/event'
import * as monitorApi from '@/api/monitor'
import { EVENT_TYPE_LABEL } from '@/utils/constants'
import { formatDateTime, pickItems, prettyJson } from '@/utils/format'

const correlationId = ref('')
const eventType = ref('')
const limit = ref(100)
const events = ref([])
const loading = ref(false)
const error = ref('')

const correlationCount = computed(
  () => new Set(events.value.map((item) => item.correlation_id).filter(Boolean)).size
)

function typeTag(type) {
  const value = String(type || '')
  if (value.startsWith('task')) return 'primary'
  if (value.startsWith('tool')) return 'warning'
  if (value.startsWith('approval')) return 'danger'
  if (value.startsWith('agent')) return 'success'
  return 'info'
}

function filterByCorrelation(id) {
  correlationId.value = id
  loadEvents()
}

async function loadEvents() {
  loading.value = true
  error.value = ''
  const params = {
    page: 1,
    page_size: limit.value,
    correlation_id: correlationId.value.trim() || undefined,
    event_type: eventType.value || undefined
  }
  try {
    const data = await eventApi.listEvents(params)
    events.value = pickItems(data)
    if (!events.value.length && data?.events) events.value = pickItems(data.events)
  } catch {
    try {
      const fallback = await monitorApi.getEvents({
        event_type: eventType.value || undefined,
        limit: limit.value
      })
      events.value = pickItems(fallback)
    } catch {
      events.value = []
      error.value = '事件接口不可用，请确认后端 /events 已启动'
    }
  } finally {
    loading.value = false
  }
}

function reset() {
  correlationId.value = ''
  eventType.value = ''
  limit.value = 100
  loadEvents()
  ElMessage.info('已重置筛选条件')
}

onMounted(loadEvents)
</script>

<style scoped>
.trace-summary {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 4px;
  border-top: 1px dashed var(--cs-border);
}

.trace-payload {
  margin: 8px 20px;
  max-height: 260px;
}
</style>
