<template>
  <el-collapse v-model="active" class="agent-thinking">
    <el-collapse-item name="thinking">
      <template #title>
        <div class="agent-thinking__title">
          <el-icon><MagicStick /></el-icon>
          <span>思考过程</span>
          <el-tag size="small" type="info" round>{{ items.length }} 段</el-tag>
        </div>
      </template>

      <div class="thinking-list">
        <div v-for="(item, index) in items" :key="index" class="thinking-item">
          <span class="thinking-item__index">{{ index + 1 }}</span>
          <div class="thinking-item__main">
            <p class="thinking-item__text">{{ item.text }}</p>
            <span v-if="item.timestamp" class="thinking-item__time">{{ formatTime(item.timestamp) }}</span>
          </div>
        </div>
      </div>
    </el-collapse-item>
  </el-collapse>
</template>

<script setup>
/** Agent 思考过程折叠面板。 */
import { ref } from 'vue'
import { formatTime } from '@/utils/format'

defineProps({
  items: { type: Array, default: () => [] }
})

const active = ref([])
</script>

<style scoped>
.agent-thinking {
  border: 1px solid var(--cs-border);
  border-radius: var(--cs-radius-sm);
  background: #fbfcff;
  overflow: hidden;
}

.agent-thinking :deep(.el-collapse-item__header) {
  padding: 0 12px;
  height: 36px;
  background: transparent;
  font-size: 12px;
  color: var(--cs-text-secondary);
  border-bottom: none;
}

.agent-thinking :deep(.el-collapse-item__wrap) {
  background: transparent;
  border-bottom: none;
}

.agent-thinking :deep(.el-collapse-item__content) {
  padding: 0 12px 10px;
}

.agent-thinking__title {
  display: flex;
  align-items: center;
  gap: 6px;
}

.thinking-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.thinking-item {
  display: flex;
  gap: 8px;
}

.thinking-item__index {
  flex-shrink: 0;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #e7ecff;
  color: var(--cs-primary);
  font-size: 11px;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-top: 1px;
}

.thinking-item__main {
  min-width: 0;
}

.thinking-item__text {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: #5a6a86;
  white-space: pre-wrap;
  word-break: break-word;
}

.thinking-item__time {
  font-size: 11px;
  color: var(--cs-text-muted);
}
</style>
