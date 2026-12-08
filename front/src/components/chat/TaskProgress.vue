<template>
  <div class="task-progress">
    <div class="task-progress__head">
      <span class="task-progress__title">
        <el-icon><List /></el-icon>执行计划
      </span>
      <el-tag size="small" :type="done ? 'success' : 'primary'" round>
        {{ done ? '已完成' : '执行中' }}
      </el-tag>
    </div>

    <ul v-if="steps.length" class="task-progress__steps">
      <li
        v-for="(step, index) in steps"
        :key="index"
        class="step"
        :class="`step--${normalizeStatus(step.status)}`"
      >
        <span class="step__dot">
          <el-icon>
            <component :is="stepIcon(step)" />
          </el-icon>
        </span>
        <div class="step__main">
          <span class="step__title">{{ step.title || step.name || `步骤 ${index + 1}` }}</span>
          <span v-if="step.agent" class="step__agent">{{ step.agent }}</span>
        </div>
        <span class="step__status">{{ statusText(step.status) }}</span>
      </li>
    </ul>

    <div v-else class="text-muted text-small">暂无计划步骤</div>

    <div v-if="done" class="task-progress__footer">
      <el-icon class="text-success"><CircleCheckFilled /></el-icon>
      <span>任务完成</span>
      <span v-if="Number(elapsedMs)" class="text-muted">· 耗时 {{ formatDuration(elapsedMs) }}</span>
      <span v-if="taskNo" class="mono text-muted">· {{ taskNo }}</span>
    </div>
  </div>
</template>

<script setup>
/** 任务执行计划与进度：展示规划步骤及完成状态。 */
import { computed } from 'vue'
import { formatDuration, pickItems } from '@/utils/format'

const props = defineProps({
  steps: { type: Array, default: () => [] },
  done: { type: Boolean, default: false },
  elapsedMs: { type: [Number, String], default: 0 },
  taskNo: { type: String, default: '' },
  progress: { type: Number, default: 0 }
})

const steps = computed(() => pickItems(props.steps))

function normalizeStatus(status) {
  const value = String(status || (props.done ? 'done' : 'pending'))
  if (['done', 'completed', 'succeeded', 'success', 'finished'].includes(value)) return 'done'
  if (['running', 'in_progress', 'executing'].includes(value)) return 'running'
  if (['failed', 'error'].includes(value)) return 'failed'
  return 'pending'
}

function stepIcon(step) {
  const status = normalizeStatus(step.status)
  if (status === 'done') return 'CircleCheckFilled'
  if (status === 'running') return 'Loading'
  if (status === 'failed') return 'CircleCloseFilled'
  return 'Clock'
}

function statusText(status) {
  const map = {
    done: '已完成',
    completed: '已完成',
    running: '执行中',
    in_progress: '执行中',
    failed: '失败',
    pending: '待执行'
  }
  return map[String(status || '')] || (props.done ? '已完成' : '待执行')
}
</script>

<style scoped>
.task-progress {
  border: 1px solid var(--cs-border);
  border-radius: var(--cs-radius-sm);
  background: #ffffff;
  padding: 10px 12px 12px;
}

.task-progress__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.task-progress__title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--cs-text-secondary);
}

.task-progress__steps {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.step {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
}

.step__dot {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f0f2f8;
  color: var(--cs-text-muted);
  font-size: 12px;
  flex-shrink: 0;
}

.step--done .step__dot {
  background: #e8f8ec;
  color: var(--cs-success);
}

.step--running .step__dot {
  background: var(--cs-primary-soft);
  color: var(--cs-primary);
  animation: cs-pulse 1.6s ease-in-out infinite;
}

.step--failed .step__dot {
  background: #fdeceb;
  color: var(--cs-danger);
}

.step__main {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.step__title {
  color: var(--cs-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.step__agent {
  font-size: 11px;
  color: var(--cs-primary);
  background: var(--cs-primary-soft);
  padding: 1px 6px;
  border-radius: 999px;
  flex-shrink: 0;
}

.step__status {
  font-size: 11px;
  color: var(--cs-text-muted);
  flex-shrink: 0;
}

.task-progress__footer {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 10px;
  padding-top: 8px;
  border-top: dashed 1px var(--cs-border);
  font-size: 12px;
  color: var(--cs-text-secondary);
}
</style>
