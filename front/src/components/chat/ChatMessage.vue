<template>
  <div class="chat-message" :class="`chat-message--${role}`">
    <!-- 助手消息 -->
    <template v-if="role === 'assistant'">
      <div class="chat-message__avatar">
        <el-icon><Service /></el-icon>
      </div>

      <div class="chat-message__body">
        <div class="chat-message__meta">
          <span class="chat-message__sender">智能客服</span>
          <span class="text-muted text-small">{{ formatTime(message.createdAt) }}</span>
          <el-tag v-if="!message.done" size="small" type="primary" effect="plain" round>
            生成中
          </el-tag>
        </div>

        <AgentThinking
          v-if="message.thinking && message.thinking.length"
          :items="message.thinking"
          class="chat-message__block"
        />

        <TaskProgress
          v-if="message.plan && message.plan.length"
          :steps="message.plan"
          :done="Boolean(message.done)"
          :elapsed-ms="message.elapsedMs || 0"
          :task-no="message.taskNo || ''"
          class="chat-message__block"
        />

        <ToolCallCard
          v-for="call in message.toolCalls || []"
          :key="call.id || call.name"
          :call="call"
          class="chat-message__block"
        />

        <div v-if="message.content" class="chat-message__content">{{ message.content }}</div>
        <div v-else-if="!message.done" class="chat-message__content chat-message__content--pending">
          <span class="typing-dots"><i></i><i></i><i></i></span>
          <span>正在思考并调用工具…</span>
        </div>
        <div v-else-if="!message.error" class="chat-message__content text-muted">（本次无文本回复）</div>

        <el-alert
          v-if="message.error"
          type="error"
          :closable="false"
          show-icon
          :title="message.error"
          class="chat-message__block"
        />

        <div class="chat-message__actions">
          <el-button text size="small" :disabled="!message.content" @click="copy">
            <el-icon><CopyDocument /></el-icon>复制
          </el-button>
          <span v-if="message.elapsedMs" class="text-muted text-small">
            耗时 {{ formatDuration(message.elapsedMs) }}
          </span>
        </div>
      </div>
    </template>

    <!-- 用户消息 -->
    <template v-else>
      <div class="chat-message__body chat-message__body--user">
        <div class="chat-message__bubble">{{ message.content }}</div>
        <div class="chat-message__meta chat-message__meta--right">
          <span class="text-muted text-small">{{ formatTime(message.createdAt) }}</span>
        </div>
      </div>
      <div class="chat-message__avatar chat-message__avatar--user">我</div>
    </template>
  </div>
</template>

<script setup>
/** 单条消息：用户气泡 / 助手消息（思考、计划、工具调用、正文、错误、复制）。 */
import { computed } from 'vue'
import { ElMessage } from 'element-plus'
import AgentThinking from './AgentThinking.vue'
import ToolCallCard from './ToolCallCard.vue'
import TaskProgress from './TaskProgress.vue'
import { formatDuration, formatTime } from '@/utils/format'

const props = defineProps({
  message: { type: Object, required: true }
})

const emit = defineEmits(['copy'])

const role = computed(() => props.message?.role || 'assistant')

async function copy() {
  const text = props.message?.content || ''
  if (!text) return
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
    } else {
      const textarea = document.createElement('textarea')
      textarea.value = text
      document.body.appendChild(textarea)
      textarea.select()
      document.execCommand('copy')
      document.body.removeChild(textarea)
    }
    ElMessage.success('已复制到剪贴板')
    emit('copy', text)
  } catch {
    ElMessage.warning('复制失败，请手动选择文本复制')
  }
}
</script>

<style scoped>
.chat-message {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

.chat-message--user {
  justify-content: flex-end;
}

.chat-message__avatar {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #ffffff;
  background: linear-gradient(135deg, #6d8bff, #4f6ef7);
  box-shadow: 0 4px 12px rgba(79, 110, 247, 0.28);
  font-size: 16px;
}

.chat-message__avatar--user {
  background: linear-gradient(135deg, #34d399, #10b981);
  font-size: 12px;
  font-weight: 600;
}

.chat-message__body {
  max-width: min(760px, 86%);
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.chat-message__body--user {
  align-items: flex-end;
}

.chat-message__meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--cs-text-muted);
}

.chat-message__meta--right {
  justify-content: flex-end;
}

.chat-message__sender {
  font-weight: 600;
  color: var(--cs-text-secondary);
}

.chat-message__content {
  padding: 12px 14px;
  border-radius: 4px 12px 12px 12px;
  background: #ffffff;
  border: 1px solid var(--cs-border);
  box-shadow: 0 2px 8px rgba(17, 26, 46, 0.04);
  font-size: 14px;
  line-height: 1.85;
  color: var(--cs-text);
  white-space: pre-wrap;
  word-break: break-word;
}

.chat-message__content--pending {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--cs-text-muted);
  font-size: 13px;
}

.chat-message__bubble {
  padding: 10px 14px;
  border-radius: 12px 4px 12px 12px;
  background: linear-gradient(135deg, #4f6ef7, #3f5be0);
  color: #ffffff;
  font-size: 14px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
  box-shadow: 0 6px 16px rgba(79, 110, 247, 0.24);
}

.chat-message__block {
  width: 100%;
}

.chat-message__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  opacity: 0;
  transition: opacity 0.16s ease;
}

.chat-message:hover .chat-message__actions {
  opacity: 1;
}

.typing-dots {
  display: inline-flex;
  gap: 3px;
}

.typing-dots i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--cs-primary);
  animation: typing 1.2s infinite ease-in-out;
}

.typing-dots i:nth-child(2) {
  animation-delay: 0.15s;
}

.typing-dots i:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes typing {
  0%,
  80%,
  100% {
    opacity: 0.25;
    transform: translateY(0);
  }
  40% {
    opacity: 1;
    transform: translateY(-3px);
  }
}
</style>
