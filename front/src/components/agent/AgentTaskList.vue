<template>
  <div class="agent-task-list">
    <div v-if="tasks.length" class="task-cards">
      <div v-for="task in tasks" :key="task.id || task.task_no" class="task-card">
        <div class="task-card__head">
          <div class="flex-center">
            <span class="mono text-muted">{{ task.task_no || `#${task.id}` }}</span>
            <StatusTag category="task" :status="task.status" />
          </div>
          <span class="text-muted text-small">{{ formatRelativeTime(task.created_at) }}</span>
        </div>

        <div class="task-card__title">{{ task.title || task.input?.message || '未命名任务' }}</div>

        <div class="task-card__progress">
          <el-progress
            :percentage="Number(task.progress || 0)"
            :status="progressStatus(task)"
            :stroke-width="6"
            :show-text="false"
          />
          <span class="task-card__percent">{{ Number(task.progress || 0) }}%</span>
        </div>

        <div class="task-card__footer">
          <span class="text-muted text-small">
            类型：{{ task.task_type || 'chat' }} ·
            {{ task.agent_name || `Agent #${task.agent_id ?? '—'}` }}
          </span>
          <div class="flex-center">
            <el-button text size="small" @click="$emit('view', task)">详情</el-button>
            <el-button
              v-if="!isTerminal(task.status)"
              text
              size="small"
              type="danger"
              @click="$emit('cancel', task)"
            >
              取消
            </el-button>
          </div>
        </div>

        <div v-if="task.error" class="task-card__error">{{ task.error }}</div>
      </div>
    </div>

    <el-empty v-else :description="loading ? '加载中…' : '暂无任务记录'" :image-size="90" />

    <div v-if="showPagination && total > 0" class="agent-task-list__pager">
      <el-pagination
        background
        layout="total, prev, pager, next"
        :total="total"
        :current-page="page"
        :page-size="pageSize"
        @current-change="(value) => $emit('page-change', value)"
      />
    </div>
  </div>
</template>

<script setup>
/** Agent 任务列表：状态标签、进度条、取消操作。 */
import { computed } from 'vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { formatRelativeTime } from '@/utils/format'

const props = defineProps({
  tasks: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  total: { type: Number, default: 0 },
  page: { type: Number, default: 1 },
  pageSize: { type: Number, default: 10 },
  showPagination: { type: Boolean, default: true }
})

defineEmits(['view', 'cancel', 'page-change'])

const tasks = computed(() => props.tasks || [])

function isTerminal(status) {
  return ['succeeded', 'failed', 'cancelled'].includes(String(status))
}

function progressStatus(task) {
  if (task.status === 'failed') return 'exception'
  if (task.status === 'succeeded') return 'success'
  if (task.status === 'cancelled') return 'warning'
  return ''
}
</script>

<style scoped>
.task-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 14px;
}

.task-card {
  background: var(--cs-card-bg);
  border: 1px solid var(--cs-border);
  border-radius: var(--cs-radius);
  padding: 14px 16px;
  box-shadow: var(--cs-shadow);
  transition: box-shadow 0.18s ease, transform 0.18s ease;
}

.task-card:hover {
  box-shadow: var(--cs-shadow-hover);
  transform: translateY(-1px);
}

.task-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.task-card__title {
  margin: 8px 0 10px;
  font-size: 14px;
  font-weight: 500;
  color: var(--cs-text);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.task-card__progress {
  display: flex;
  align-items: center;
  gap: 10px;
}

.task-card__progress :deep(.el-progress) {
  flex: 1;
}

.task-card__percent {
  font-size: 12px;
  color: var(--cs-text-muted);
  font-variant-numeric: tabular-nums;
}

.task-card__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 8px;
}

.task-card__error {
  margin-top: 8px;
  padding: 6px 10px;
  border-radius: 6px;
  background: #fdf0ef;
  color: var(--cs-danger);
  font-size: 12px;
}

.agent-task-list__pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}
</style>
