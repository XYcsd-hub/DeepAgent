<template>
  <div class="tool-call" :class="`tool-call--${statusKey}`">
    <div class="tool-call__head" @click="expanded = !expanded">
      <el-icon class="tool-call__icon"><Tools /></el-icon>
      <span class="tool-call__name mono">{{ call?.name || '未知工具' }}</span>
      <el-tag size="small" :type="tagType" round>{{ statusText }}</el-tag>
      <span v-if="Number(call?.durationMs)" class="text-muted text-small">
        {{ formatDuration(call.durationMs) }}
      </span>
      <span class="tool-call__spacer"></span>
      <el-icon class="tool-call__caret">
        <ArrowUp v-if="expanded" />
        <ArrowDown v-else />
      </el-icon>
    </div>

    <div v-if="expanded" class="tool-call__body">
      <div class="tool-call__block">
        <span class="detail-item__label">调用参数</span>
        <pre class="pre-box mono">{{ prettyJson(call?.args) || '{}' }}</pre>
      </div>
      <div v-if="call?.result !== null && call?.result !== undefined" class="tool-call__block">
        <span class="detail-item__label">执行结果</span>
        <pre class="pre-box mono">{{ prettyJson(call.result) }}</pre>
      </div>
      <div v-if="call?.error" class="tool-call__block">
        <span class="detail-item__label">错误信息</span>
        <pre class="pre-box mono text-danger">{{ call.error }}</pre>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 工具调用卡片：展示工具名、状态、参数与结果（可折叠）。 */
import { computed, ref } from 'vue'
import { formatDuration, prettyJson } from '@/utils/format'

const props = defineProps({
  call: { type: Object, default: () => ({}) }
})

const expanded = ref(false)

const statusKey = computed(() => props.call?.status || 'running')

const statusText = computed(() => {
  const map = { running: '调用中', success: '成功', error: '失败' }
  return map[statusKey.value] || statusKey.value
})

const tagType = computed(() => {
  if (statusKey.value === 'success') return 'success'
  if (statusKey.value === 'error') return 'danger'
  return 'primary'
})
</script>

<style scoped>
.tool-call {
  border: 1px solid var(--cs-border);
  border-radius: var(--cs-radius-sm);
  background: #ffffff;
  overflow: hidden;
}

.tool-call--success {
  border-color: #d9eddd;
}

.tool-call--error {
  border-color: #f6d7d4;
}

.tool-call__head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  cursor: pointer;
  font-size: 12px;
  background: #fbfcff;
  user-select: none;
}

.tool-call__head:hover {
  background: #f4f7ff;
}

.tool-call__icon {
  color: var(--cs-primary);
}

.tool-call__name {
  font-weight: 600;
  color: var(--cs-text);
}

.tool-call__spacer {
  flex: 1;
}

.tool-call__caret {
  color: var(--cs-text-muted);
  font-size: 12px;
}

.tool-call__body {
  padding: 10px 12px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.tool-call__block {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
</style>
