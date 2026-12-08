<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">Agent 运行任务</h2>
        <p class="page__desc">
          {{ agentName ? `${agentName} 的任务执行记录` : '查看该 Agent 的任务与执行进度' }}
        </p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push(`/agents/${agentId}`)">
          <el-icon><Back /></el-icon>返回详情
        </el-button>
        <el-button :loading="loading" @click="loadTasks">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div class="stat-grid task-stats">
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">任务总数</span>
          <span class="stat-card__icon"><el-icon><List /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(total) }}</div>
      </div>
      <div class="stat-card stat-card--success">
        <div class="stat-card__top">
          <span class="stat-card__label">运行中</span>
          <span class="stat-card__icon"><el-icon><VideoPlay /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(runningCount) }}</div>
      </div>
      <div class="stat-card stat-card--warning">
        <div class="stat-card__top">
          <span class="stat-card__label">已完成</span>
          <span class="stat-card__icon"><el-icon><CircleCheck /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(succeededCount) }}</div>
      </div>
      <div class="stat-card stat-card--danger">
        <div class="stat-card__top">
          <span class="stat-card__label">失败任务</span>
          <span class="stat-card__icon"><el-icon><CircleClose /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(failedCount) }}</div>
      </div>
    </div>

    <AgentTaskList
      :tasks="tasks"
      :loading="loading"
      :total="total"
      :page="query.page"
      :page-size="query.page_size"
      @view="openTask"
      @cancel="cancel"
      @page-change="handlePageChange"
    />

    <!-- 任务详情与事件 -->
    <el-dialog v-model="dialogVisible" title="任务执行详情" width="720px">
      <template v-if="activeTask">
        <div class="detail-grid">
          <div class="detail-item">
            <div class="detail-item__label">任务号</div>
            <div class="detail-item__value mono">{{ activeTask.task_no || activeTask.id }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">状态</div>
            <div class="detail-item__value">
              <StatusTag category="task" :status="activeTask.status" />
            </div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">类型</div>
            <div class="detail-item__value">{{ activeTask.task_type || 'chat' }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">进度</div>
            <div class="detail-item__value">
              <el-progress :percentage="Number(activeTask.progress || 0)" :stroke-width="8" />
            </div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">开始时间</div>
            <div class="detail-item__value">{{ formatDateTime(activeTask.started_at) }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">结束时间</div>
            <div class="detail-item__value">{{ formatDateTime(activeTask.finished_at) }}</div>
          </div>
        </div>

        <div v-if="activeTask.title" class="mt-12">
          <div class="detail-item__label">任务标题</div>
          <div>{{ activeTask.title }}</div>
        </div>

        <div v-if="activeTask.error" class="mt-12">
          <el-alert type="error" :closable="false" show-icon :title="activeTask.error" />
        </div>

        <div class="mt-16">
          <div class="flex-between">
            <span class="detail-item__label">执行事件</span>
            <el-button text size="small" :loading="eventsLoading" @click="loadEvents">
              <el-icon><Refresh /></el-icon>刷新事件
            </el-button>
          </div>
          <el-timeline v-if="events.length" class="mt-8 task-events">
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
          <el-empty v-else description="暂无事件记录" :image-size="60" />
        </div>
      </template>

      <template #footer>
        <el-button @click="dialogVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** Agent 任务页：任务统计、任务卡片列表、事件追溯与取消。 */
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import AgentTaskList from '@/components/agent/AgentTaskList.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as agentApi from '@/api/agent'
import * as taskApi from '@/api/task'
import {
  errorText,
  formatDateTime,
  formatNumber,
  pickItems,
  pickTotal,
  prettyJson
} from '@/utils/format'

const route = useRoute()
const router = useRouter()

const agentId = computed(() => route.params.id)
const agentName = ref('')
const tasks = ref([])
const total = ref(0)
const loading = ref(false)
const query = reactive({ page: 1, page_size: 12 })

const dialogVisible = ref(false)
const activeTask = ref(null)
const events = ref([])
const eventsLoading = ref(false)

const runningCount = computed(
  () => tasks.value.filter((item) => ['running', 'pending', 'waiting_approval'].includes(item.status)).length
)
const succeededCount = computed(() => tasks.value.filter((item) => item.status === 'succeeded').length)
const failedCount = computed(() => tasks.value.filter((item) => ['failed', 'cancelled'].includes(item.status)).length)

async function loadAgentName() {
  try {
    const data = await agentApi.getAgent(agentId.value)
    agentName.value = data?.name || ''
  } catch {
    agentName.value = ''
  }
}

async function loadTasks() {
  loading.value = true
  try {
    const data = await agentApi.getAgentTasks(agentId.value, { ...query })
    tasks.value = pickItems(data)
    total.value = pickTotal(data, tasks.value.length)
    if (!tasks.value.length && !total.value) {
      // 兜底：按 agent_id 从任务列表查询
      const fallback = await taskApi.listTasks({ agent_id: agentId.value, ...query })
      tasks.value = pickItems(fallback)
      total.value = pickTotal(fallback, tasks.value.length)
    }
  } catch {
    tasks.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function handlePageChange(page) {
  query.page = page
  loadTasks()
}

async function openTask(task) {
  activeTask.value = task
  events.value = []
  dialogVisible.value = true
  loadEvents()
}

async function loadEvents() {
  if (!activeTask.value?.id) return
  eventsLoading.value = true
  try {
    events.value = pickItems(await taskApi.getTaskEvents(activeTask.value.id))
  } catch {
    events.value = []
  } finally {
    eventsLoading.value = false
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
  } catch (error) {
    ElMessage.error(errorText(error, '取消失败'))
  }
}

watch(agentId, () => {
  query.page = 1
  loadAgentName()
  loadTasks()
})

onMounted(() => {
  loadAgentName()
  loadTasks()
})
</script>

<style scoped>
.task-stats :deep(.stat-card__value) {
  font-size: 24px;
}

.task-events {
  max-height: 340px;
  overflow-y: auto;
  padding-right: 6px;
}
</style>
