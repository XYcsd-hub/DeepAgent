<template>
  <div class="chat-input">
    <div class="chat-input__box" :class="{ 'chat-input__box--disabled': disabled }">
      <el-input
        v-model="text"
        type="textarea"
        :autosize="{ minRows: 2, maxRows: 6 }"
        resize="none"
        maxlength="2000"
        :disabled="disabled"
        placeholder="请输入您的问题，Enter 发送，Shift + Enter 换行…"
        class="chat-input__textarea"
        @keydown.enter.exact.prevent="submit"
      />
      <div class="chat-input__toolbar">
        <span class="chat-input__count">{{ text.length }} / 2000</span>
        <div class="chat-input__actions">
          <el-button text size="small" :disabled="!text && !disabled" @click="handleClear">
            <el-icon><Delete /></el-icon>清空
          </el-button>
          <el-button
            v-if="streaming"
            type="danger"
            plain
            size="small"
            @click="$emit('stop')"
          >
            <el-icon><VideoPause /></el-icon>停止生成
          </el-button>
          <el-button
            type="primary"
            size="small"
            :loading="sending"
            :disabled="disabled && !streaming"
            @click="submit"
          >
            <el-icon><Promotion /></el-icon>发送
          </el-button>
        </div>
      </div>
    </div>
    <p class="chat-input__hint">
      回答由 Deep Agent 生成，涉及退款等高风险操作会自动转人工审批。
    </p>
  </div>
</template>

<script setup>
/** 消息输入区：Enter 发送、Shift+Enter 换行、停止生成、清空。 */
import { ref } from 'vue'
import { ElMessageBox } from 'element-plus'

const props = defineProps({
  sending: { type: Boolean, default: false },
  streaming: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false }
})

const emit = defineEmits(['send', 'stop', 'clear'])

const text = ref('')

function submit() {
  const content = text.value.trim()
  if (!content) {
    return
  }
  if (props.sending || props.streaming) return
  emit('send', content)
  text.value = ''
}

async function handleClear() {
  if (!text.value) return
  try {
    await ElMessageBox.confirm('确认清空当前输入内容？', '清空输入', {
      confirmButtonText: '清空',
      cancelButtonText: '取消',
      type: 'warning'
    })
  } catch {
    return
  }
  text.value = ''
  emit('clear')
}

function setText(value) {
  text.value = value
  submit()
}

defineExpose({ setText, focus: () => {} })
</script>

<style scoped>
.chat-input {
  flex-shrink: 0;
  padding: 12px 20px 10px;
  background: #ffffff;
  border-top: 1px solid var(--cs-border);
}

.chat-input__box {
  border: 1px solid var(--cs-border);
  border-radius: 12px;
  background: #fbfcff;
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
  overflow: hidden;
}

.chat-input__box:focus-within {
  border-color: var(--cs-primary);
  box-shadow: 0 0 0 3px rgba(79, 110, 247, 0.12);
}

.chat-input__box--disabled {
  opacity: 0.75;
}

.chat-input__textarea :deep(.el-textarea__inner) {
  border: none;
  box-shadow: none;
  background: transparent;
  padding: 12px 14px 4px;
  font-size: 14px;
  line-height: 1.7;
}

.chat-input__toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px 8px;
}

.chat-input__count {
  font-size: 11px;
  color: var(--cs-text-muted);
}

.chat-input__actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.chat-input__hint {
  margin: 6px 2px 0;
  font-size: 11px;
  color: var(--cs-text-muted);
  text-align: center;
}
</style>
