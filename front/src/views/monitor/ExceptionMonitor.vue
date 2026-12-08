<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">异常监控</h2>
        <p class="page__desc">
          近 24 小时失败任务、失败工具、异常事件与核心依赖健康（
          <code class="mono">/monitor/exceptions</code>）。
        </p>
      </div>
      <div class="page__actions">
        <el-button :loading="loading" @click="refresh">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div class="stat-grid">
      <div class="card stat-card">
        <span class="stat-card__label">整体状态</span>
        <el-tag :type="severityType" effect="dark" size="large" round>
          {{ severityText }}
        </el-tag>
      </div>
      <div class="card stat-card">
        <span class="stat-card__label">失败任务</span>
        <span class="stat-card__value">{{ summary.failed_runs || 0 }}</span>
      </div>
      <div class="card stat-card">
        <span class="stat-card__label">失败工具</span>
        <span class="stat-card__value">{{ summary.failed_tools || 0 }}</span>
      </div>
      <div class="card stat-card">
        <span class="stat-card__label">异常依赖</span>
        <span class="stat-card__value">{{ summary.unhealthy_dependencies || 0 }}</span>
      </div>
    </div>

    <div class="card">
      <div class="card__head">
        <span class="card__title">依赖健康</span>
        <span class="text-muted text-small">生成时间 {{ formatDateTime(generatedAt) }}</span>
      </div>
      <div class="card__body">
        <el-table :data="dependencies" size="small" border>
          <el-table-column prop="name" label="组件" width="140" />
          <el-table-column label="状态" width="120" align="center">
            <template #default="{ row }">
              <el-tag :type="row.healthy ? 'success' : 'danger'" size="small" round>
                {{ row.healthy ? '正常' : '异常' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="detail" label="详情" min-width="240" show-overflow-tooltip />
        </el-table>
      </div>
    </div>

    <div class="card">
      <div class="card__head">
        <span class="card__title">异常明细</span>
        <el-tag size="small" type="info" round>{{ items.length }} 条</el-tag>
      </div>
      <div class="card__body">
        <el-table v-if="items.length" :data="items" size="small" border>
          <el-table-column prop="type" label="类型" width="140">
            <template #default="{ row }">{{ typeLabel(row.type) }}</template>
          </el-table-column>
          <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
          <el-table-column prop="error" label="错误" min-width="260" show-overflow-tooltip />
          <el-table-column prop="run_id" label="运行 ID" min-width="180" show-overflow-tooltip />
          <el-table-column prop="time" label="时间" width="170">
            <template #default="{ row }">{{ formatDateTime(row.time) }}</template>
          </el-table-column>
        </el-table>
        <el-empty v-else description="近 24 小时没有异常记录" :image-size="80" />
      </div>
    </div>

    <div class="card">
      <div class="card__head">
        <span class="card__title">工具执行日志</span>
        <div class="flex-center">
          <el-select v-model="filters.status" clearable placeholder="状态" style="width: 110px" @change="loadLogs">
            <el-option label="成功" value="success" />
            <el-option label="失败" value="failed" />
            <el-option label="运行中" value="running" />
          </el-select>
          <el-input
            v-model="filters.tool_name"
            clearable
            placeholder="工具名称"
            style="width: 170px"
            @keyup.enter="loadLogs"
          />
          <el-input
            v-model="filters.run_id"
            clearable
            placeholder="运行 ID"
            style="width: 190px"
            @keyup.enter="loadLogs"
          />
          <el-button :loading="logLoading" @click="loadLogs">查询</el-button>
        </div>
      </div>
      <div class="card__body">
        <el-table v-loading="logLoading" :data="logs" size="small" border>
          <el-table-column prop="tool_name" label="工具" min-width="150" />
          <el-table-column prop="status" label="状态" width="100" align="center">
            <template #default="{ row }">
              <el-tag :type="row.status === 'failed' ? 'danger' : 'success'" size="small" round>
                {{ row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="run_id" label="运行 ID" min-width="180" show-overflow-tooltip />
          <el-table-column prop="duration_ms" label="耗时(ms)" width="110" align="right" />
          <el-table-column prop="error_message" label="错误" min-width="220" show-overflow-tooltip />
          <el-table-column prop="started_at" label="开始时间" width="170">
            <template #default="{ row }">{{ formatDateTime(row.started_at) }}</template>
          </el-table-column>
        </el-table>
        <el-pagination
          class="pager"
          background
          layout="total, prev, pager, next"
          :total="logTotal"
          :current-page="filters.page"
          :page-size="filters.page_size"
          @current-change="handlePageChange"
        />
      </div>
    </div>
  </div>
</template>

<script setup>
/** 异常监控：失败任务/工具/事件、依赖健康与工具执行日志。 */
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import * as monitorApi from '@/api/monitor'
import { errorText, formatDateTime } from '@/utils/format'

const loading = ref(false)
const logLoading = ref(false)
const severity = ref('ok')
const summary = ref({})
const dependencies = ref([])
const items = ref([])
const generatedAt = ref('')
const logs = ref([])
const logTotal = ref(0)

const filters = reactive({
  run_id: '',
  tool_name: '',
  status: '',
  page: 1,
  page_size: 20
})

const TYPE_LABEL = {
  agent_run: '任务失败',
  tool_execution: '工具失败',
  event: '异常事件'
}

const severityType = computed(() => {
  if (severity.value === 'critical') return 'danger'
  if (severity.value === 'warning') return 'warning'
  return 'success'
})

const severityText = computed(() => {
  if (severity.value === 'critical') return '严重'
  if (severity.value === 'warning') return '警告'
  return '正常'
})

function typeLabel(value) {
  return TYPE_LABEL[value] || value || '异常'
}

async function loadExceptions() {
  loading.value = true
  try {
    const data = await monitorApi.getExceptions()
    severity.value = data?.severity || 'ok'
    summary.value = data?.summary || {}
    dependencies.value = data?.dependencies || []
    items.value = data?.items || []
    generatedAt.value = data?.generated_at || ''
  } catch (error) {
    severity.value = 'critical'
    summary.value = {}
    dependencies.value = []
    items.value = []
    ElMessage.error(errorText(error, '异常数据加载失败'))
  } finally {
    loading.value = false
  }
}

async function loadLogs() {
  logLoading.value = true
  try {
    const data = await monitorApi.getToolLogs({
      run_id: filters.run_id || undefined,
      tool_name: filters.tool_name || undefined,
      status: filters.status || undefined,
      page: filters.page,
      page_size: filters.page_size
    })
    logs.value = data?.items || []
    logTotal.value = Number(data?.total || 0)
  } catch (error) {
    logs.value = []
    logTotal.value = 0
    ElMessage.error(errorText(error, '工具日志加载失败'))
  } finally {
    logLoading.value = false
  }
}

function handlePageChange(page) {
  filters.page = page
  loadLogs()
}

function refresh() {
  filters.page = 1
  loadExceptions()
  loadLogs()
}

onMounted(refresh)
</script>

<style scoped>
.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.stat-card {
  padding: 18px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.stat-card__label {
  color: var(--cs-text-muted);
  font-size: 13px;
}

.stat-card__value {
  font-size: 26px;
  font-weight: 700;
  color: var(--cs-text);
  font-variant-numeric: tabular-nums;
}

.pager {
  margin-top: 14px;
  justify-content: flex-end;
}

@media (max-width: 1100px) {
  .stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
