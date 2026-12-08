<template>
  <div ref="scroller" class="chat-window">
    <!-- 空状态：品牌引导 + 示例问题 -->
    <div v-if="!messages.length" class="chat-empty">
      <div class="chat-empty__logo">
        <el-icon :size="30"><Service /></el-icon>
      </div>
      <h2 class="chat-empty__title">您好，我是智能客服助手</h2>
      <p class="chat-empty__desc">
        我可以查询订单与物流、处理退款申请、创建工单与投诉，
        复杂问题会自动规划步骤并调用工具完成。
      </p>

      <div class="chat-empty__examples">
        <button
          v-for="question in examples"
          :key="question"
          class="example-chip"
          @click="$emit('example', question)"
        >
          <el-icon><ChatLineSquare /></el-icon>
          <span>{{ question }}</span>
        </button>
      </div>

      <div class="chat-empty__tips">
        <span><el-icon><Promotion /></el-icon>直接描述问题即可</span>
        <span><el-icon><MagicStick /></el-icon>支持多轮上下文</span>
        <span><el-icon><Stamp /></el-icon>高风险操作转人工审批</span>
      </div>
    </div>

    <!-- 消息列表 -->
    <div v-else class="chat-messages">
      <ChatMessage
        v-for="message in messages"
        :key="message.id"
        :message="message"
        @copy="$emit('copy', $event)"
      />

      <div v-if="streaming" class="chat-streaming">
        <el-icon class="is-loading"><Loading /></el-icon>
        <span>Agent 正在执行，请稍候…</span>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 对话窗口：空状态引导、消息列表、自动滚动到底部。 */
import { nextTick, ref, watch } from 'vue'
import ChatMessage from './ChatMessage.vue'
import { EXAMPLE_QUESTIONS } from '@/utils/constants'

const props = defineProps({
  messages: { type: Array, default: () => [] },
  streaming: { type: Boolean, default: false },
  examples: { type: Array, default: () => EXAMPLE_QUESTIONS }
})

defineEmits(['example', 'copy'])

const scroller = ref(null)

function scrollToBottom() {
  nextTick(() => {
    const element = scroller.value
    if (element) element.scrollTop = element.scrollHeight
  })
}

// 消息数量或内容变化时自动滚动
watch(
  () => [
    props.messages.length,
    props.messages.map((item) => `${item.content?.length || 0}-${item.toolCalls?.length || 0}-${item.thinking?.length || 0}`).join(',')
  ],
  scrollToBottom,
  { flush: 'post' }
)

watch(
  () => props.streaming,
  (value) => {
    if (value) scrollToBottom()
  }
)

defineExpose({ scrollToBottom })
</script>

<style scoped>
.chat-window {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 20px 22px;
  background:
    radial-gradient(circle at 100% 0%, #f2f5ff 0%, transparent 42%),
    radial-gradient(circle at 0% 100%, #f5f8ff 0%, transparent 38%),
    #f7f9fd;
}

.chat-messages {
  display: flex;
  flex-direction: column;
  gap: 18px;
  max-width: 980px;
  margin: 0 auto;
}

.chat-empty {
  height: 100%;
  min-height: 380px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 24px;
}

.chat-empty__logo {
  width: 62px;
  height: 62px;
  border-radius: 18px;
  background: linear-gradient(135deg, #6d8bff, #4f6ef7);
  color: #ffffff;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 12px 28px rgba(79, 110, 247, 0.32);
  margin-bottom: 18px;
}

.chat-empty__title {
  margin: 0 0 8px;
  font-size: 20px;
  font-weight: 600;
  color: var(--cs-text);
}

.chat-empty__desc {
  margin: 0 0 22px;
  max-width: 520px;
  font-size: 13px;
  line-height: 1.8;
  color: var(--cs-text-muted);
}

.chat-empty__examples {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  width: 100%;
  max-width: 620px;
}

.example-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 11px 14px;
  border-radius: 10px;
  border: 1px solid var(--cs-border);
  background: #ffffff;
  color: var(--cs-text-secondary);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: all 0.16s ease;
  font-family: inherit;
}

.example-chip:hover {
  border-color: var(--cs-primary);
  color: var(--cs-primary);
  box-shadow: 0 6px 16px rgba(79, 110, 247, 0.12);
  transform: translateY(-1px);
}

.chat-empty__tips {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
  justify-content: center;
  margin-top: 26px;
  font-size: 12px;
  color: var(--cs-text-muted);
}

.chat-empty__tips span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.chat-streaming {
  display: flex;
  align-items: center;
  gap: 8px;
  align-self: flex-start;
  padding: 6px 12px;
  border-radius: 999px;
  background: #eef1ff;
  color: var(--cs-primary);
  font-size: 12px;
  margin-left: 44px;
}

@media (max-width: 768px) {
  .chat-window {
    padding: 14px;
  }

  .chat-empty__examples {
    grid-template-columns: 1fr;
  }
}
</style>
