<template>
  <div class="agent-status" :class="`agent-status--${stateKey}`">
    <span class="dot" :class="dotClass"></span>
    <span class="agent-status__text">{{ stateLabel }}</span>
    <span v-if="runningTasks" class="agent-status__tasks">· {{ runningTasks }} 个任务运行中</span>
  </div>
</template>

<script setup>
/** Agent 运行状态徽标：颜色随生命周期状态变化。 */
import { computed } from 'vue'
import { resolveStatus } from '@/utils/constants'

const props = defineProps({
  /** 生命周期状态：created/ready/running/paused/stopped/failed */
  state: { type: String, default: '' },
  runningTasks: { type: [Number, String], default: 0 }
})

const stateKey = computed(() => {
  const value = String(props.state || 'stopped')
  if (['running', 'initializing'].includes(value)) return 'running'
  if (['ready', 'created'].includes(value)) return 'ready'
  if (value === 'failed') return 'error'
  return 'idle'
})

const stateLabel = computed(() => resolveStatus('agent', props.state || 'stopped').label)

const dotClass = computed(() => {
  if (stateKey.value === 'running') return 'dot--pulse'
  if (stateKey.value === 'ready') return ''
  if (stateKey.value === 'error') return 'dot--danger'
  return 'dot--info'
})
</script>

<style scoped>
.agent-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 12px;
  border-radius: 999px;
  font-size: 12px;
  background: #f4f6fa;
  color: var(--cs-text-secondary);
  border: 1px solid var(--cs-border);
}

.agent-status--running {
  background: #eef1ff;
  color: var(--cs-primary);
  border-color: #dbe2ff;
}

.agent-status--ready {
  background: #eef9f1;
  color: #2c8a3f;
  border-color: #d6ecdb;
}

.agent-status--error {
  background: #fdf0ef;
  color: var(--cs-danger);
  border-color: #f7d8d5;
}

.agent-status__tasks {
  color: inherit;
  opacity: 0.85;
}
</style>
