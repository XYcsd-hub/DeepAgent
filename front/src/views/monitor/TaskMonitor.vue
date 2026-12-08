<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">任务监控</h2>
        <p class="page__desc">实时查看 Agent 任务执行状态，支持取消与事件追溯。</p>
      </div>
      <div class="page__actions">
        <el-switch v-model="autoRefresh" active-text="自动刷新" inline-prompt />
        <el-button :loading="loading" @click="loadTasks">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div class="stat-grid">
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">运行中</span>
          <span class="stat-card__icon"><el-icon><VideoPlay /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(runningCount) }}</div>
        <div class="stat-card__hint">/monitor/tasks</div>
      </div>
      <div class="stat-card stat-card--warning">
        <div class="stat-card__top">
          <span class="stat-card__label">排队中</span>
          <span class="stat-card__icon"><el-icon><Clock /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(pendingCount) }}</div>
      </div>
      <div class="stat-card stat-card--success">
        <div class="stat-card__top">
          <span class="stat-card__label">当前列表</span>
          <span class="stat-card__icon"><el-icon><List /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(tasks.length) }}</div>
        <div class="stat-card__hint">最多显示 100 条</div>
      </div>
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">最近刷新</span>
          <span class="stat-card__icon"><el-icon><Timer /></el-icon></span>
        </div>
        <div class="stat-card__value monitor-time">{{ lastRefreshText }}</div>
      </div>
    </div>

    <div class="card">
      <div class="card__head">
        <span class="card__title">任务列表</span>
        <span class="text-muted text-small">数据来源：GET /api/v1/monitor/tasks</span>
      </div>
      <div class="card__body card__body--flush">
        <el-table v-if="tasks.length" v-loading="loading" :data="tasks" size="small" border>
          <el-table-column prop="task_no" label="任务号" min-width="170">
            <template #default="{ row }">
              <span class="mono">{{ row.task_no || row.id }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="agent_name" label="Agent" min-width="120">
            <template #default="{ row }">{{ row.agent_name || row.agent || '—' }}</template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="110" align="center">
            <template #default="{ row }">
              <StatusTag category="task" :status="row.status" />
            </template>
          </el-table-column>
          <el-table-column prop="progress" label="进度" width="160">
            <template #default="{ row }">
              <el-progress :percentage="Number(row.progress || 0)" :stroke-width="6" />
            </template>
          </el-table-column>
          <el-table-column prop="started_at" label="开始时间" width="165">
            <template #default="{ row }">{{ formatDateTime(row.started_at || row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="150" align="center" fixed="right">
            <template #default="{ row }">
              <el-button text size="small" type="primary" @click="openDetail(row)">事件</el-button>
              <el-button
                text
                size="small"
                type="danger"
                :disabled="['succeeded', 'failed', 'cancelled'].includes(row.status)"
                @click="cancel(row)"
              >
                取消
              </el-button>
            </template>
          </el-table-column>
          <template #empty>
            <el-empty description="暂无运行任务" :image-size="76" />
          </template>
        </el-table>

        <el-empty v-else :description="error || '暂无任务数据（后端未启动或没有运行中的任务）'" :image-size="86" />
      </div>
    </div>

    <el-dialog v-model="dialogVisible" title="任务事件" width="680px">
      <template v-if="activeTask">
        <div class="flex-between">
          <span class="mono">{{ activeTask.task_no || activeTask.id }}</span>
          <StatusTag category="task" :status="activeTask.status" />
        </div>
        <el-timeline v-if="events.length" class="mt-16 task-events">
          <el-timeline-item
            v-for="(event, index) in events"
            :key="index"
            :timestamp="formatDateTime(event.timestamp || event.created_at)"
            placement="top"
          >
            <span class="mono text-small">{{ event.type || event.event_type }}</span>
            <pre class="pre-box mono mt-8">{{ prettyJson(event.payload || event.data) }}</pre>
          </el-timeline-item>
        </el-timeline>
        <el-empty v-else description="暂无事件记录" :image-size="66" />
      </template>
      <template #footer>
        <el-button @click="dialogVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 任务监控：运行中任务列表、自动刷新、取消与事件查看。 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import StatusTag from '@/components/common/StatusTag.vue'
import * as monitorApi from '@/api/monitor'
import * as taskApi from '@/api/task'
import { formatDateTime, formatNumber, pickItems, prettyJson } from '@/utils/format'

const tasks = ref([])
const loading = ref(false)
const error = ref('')
const autoRefresh = ref(true)
const lastRefresh = ref('')

const dialogVisible = ref(false)
const activeTask = ref(null)
const events = ref([])

let timer = null

const runningCount = computed(() => tasks.value.filter((item) => item.status === 'running').length)
const pendingCount = computed(() => tasks.value.filter((item) => item.status === 'pending').length)
const lastRefreshText = computed(() => (lastRefresh.value ? formatDateTime(lastRefresh.value).slice(11) : '—'))

async function loadTasks() {
  loading.value = true
  error.value = ''
  try {
    const data = await monitorApi.getTasks({ limit: 100 })
    tasks.value = pickItems(data)
    if (!tasks.value.length && data?.tasks) tasks.value = pickItems(data.tasks)
    lastRefresh.value = new Date().toISOString()
  } catch {
    tasks.value = []
    error.value = '任务接口不可用，请确认后端 /monitor/tasks 已启动'
  } finally {
    loading.value = false
  }
}

async function openDetail(task) {
  activeTask.value = task
  dialogVisible.value = true
  events.value = []
  try {
    events.value = pickItems(await taskApi.getTaskEvents(task.id))
  } catch {
    events.value = []
  }
}

async function cancel(task) {
  try {
    await ElMessageBox.confirm(`确认取消任务 ${task.task_no || task.id}？`, '取消任务', {
      type: 'warning',
      confirmButtonText: '取消任务',
      cancelButtonText: '返回'
    })
  } catch {
    return
  }
  try {
    await taskApi.cancelTask(task.id)
    ElMessage.success('任务已取消')
    loadTasks()
  } catch (err) {
    ElMessage.error('取消失败，请稍后重试')
  }
}

function startTimer() {
  stopTimer()
  timer = setInterval(() => {
    if (autoRefresh.value && !document.hidden) loadTasks()
  }, 15000)
}

function stopTimer() {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
}

watch(autoRefresh, (value) => {
  if (value) loadTasks()
})

onMounted(() => {
  loadTasks()
  startTimer()
})

onBeforeUnmount(stopTimer)
</script>

<style scoped>
.monitor-time {
  font-size: 20px !important;
}

.task-events {
  max-height: 380px;
  overflow-y: auto;
  padding-right: 6px;
}
</style>
