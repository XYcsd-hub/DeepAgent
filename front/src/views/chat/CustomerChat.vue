<template>
  <div class="page chat-page">
    <div class="page__head">
      <div>
        <h2 class="page__title">智能客服</h2>
        <p class="page__desc">
          由 Deep Agent 驱动：自动规划步骤、调用业务工具、检索知识库，高风险操作转人工审批。
        </p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/chat/history')">
          <el-icon><Clock /></el-icon>历史会话
        </el-button>
        <el-button :disabled="streaming" @click="handleNew">
          <el-icon><Plus /></el-icon>新建会话
        </el-button>
      </div>
    </div>

    <div class="chat-layout">
      <!-- 左侧会话列表 -->
      <aside class="chat-side card">
        <div class="chat-side__head">
          <span class="text-strong">会话列表</span>
          <el-button text size="small" :loading="conversationsLoading" @click="refreshConversations">
            <el-icon><Refresh /></el-icon>
          </el-button>
        </div>

        <el-input
          v-model="conversationKeyword"
          size="small"
          clearable
          placeholder="搜索会话标题"
          class="chat-side__search"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>

        <div v-loading="conversationsLoading" class="chat-side__list scroll-y">
          <button
            v-for="item in filteredConversations"
            :key="item.id"
            class="conversation"
            :class="{ 'conversation--active': item.id === currentId }"
            @click="openConversation(item)"
          >
            <div class="conversation__title">{{ item.title || '新会话' }}</div>
            <div class="conversation__meta">
              <span>{{ formatRelativeTime(item.last_message_at || item.updated_at) }}</span>
              <span
                class="conversation__status"
                :class="{ 'conversation__status--closed': (item.status || 'active') !== 'active' }"
              >
                {{ conversationStatusLabel(item.status) }}
              </span>
            </div>
          </button>

          <el-empty
            v-if="!filteredConversations.length"
            :description="conversations.length ? '无匹配会话' : '暂无历史会话'"
            :image-size="64"
          />
        </div>

        <div class="chat-side__footer">
          <el-button text size="small" :disabled="!currentId" @click="removeCurrent">
            <el-icon><Delete /></el-icon>删除当前会话
          </el-button>
        </div>
      </aside>

      <!-- 右侧聊天窗口 -->
      <section class="chat-main card">
        <div class="chat-main__head">
          <div class="flex-center">
            <span class="chat-main__title">
              {{ currentConversation?.title || '新会话' }}
            </span>
            <el-tag v-if="currentNo" size="small" type="info" round class="mono">{{ currentNo }}</el-tag>
            <el-tag v-else size="small" type="success" effect="plain" round>会话中</el-tag>
          </div>
          <div class="flex-center">
            <span class="text-muted text-small">
              客户 ID：
              <el-input-number
                v-model="customerId"
                :min="1"
                :controls="false"
                size="small"
                placeholder="可选"
                style="width: 90px"
              />
            </span>
            <el-tooltip content="清空当前对话">
              <el-button text size="small" :disabled="streaming" @click="handleClear">
                <el-icon><Delete /></el-icon>清空
              </el-button>
            </el-tooltip>
          </div>
        </div>

        <ChatWindow
          ref="chatWindowRef"
          :messages="messages"
          :streaming="streaming"
          @example="handleExample"
        />

        <ChatInput
          ref="chatInputRef"
          :sending="sending"
          :streaming="streaming"
          @send="handleSend"
          @stop="stopGenerating"
          @clear="handleClear"
        />
      </section>
    </div>
  </div>
</template>

<script setup>
/** 智能客服对话页：会话列表 + 流式聊天窗口。 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import ChatWindow from '@/components/chat/ChatWindow.vue'
import ChatInput from '@/components/chat/ChatInput.vue'
import { useChatStore } from '@/stores/chat'
import { useChat } from '@/composables/useChat'
import { formatRelativeTime } from '@/utils/format'

const route = useRoute()
const router = useRouter()
const store = useChatStore()
const { send, stopGenerating, clear, sending, streaming } = useChat()

const chatWindowRef = ref(null)
const chatInputRef = ref(null)
const conversationKeyword = ref('')
const customerId = computed({
  get: () => store.customerId,
  set: (value) => {
    store.customerId = value
  }
})

const conversations = computed(() => store.conversations)
const conversationsLoading = computed(() => store.conversationsLoading)
const messages = computed(() => store.messages)
const currentId = computed(() => store.currentId)
const currentNo = computed(() => store.currentNo)
const currentConversation = computed(() => store.currentConversation)

/** 会话状态中文标签：active=进行中，其余=已结束 */
function conversationStatusLabel(status) {
  return (status || 'active') === 'active' ? '进行中' : '已结束'
}

const filteredConversations = computed(() => {
  const key = conversationKeyword.value.trim().toLowerCase()
  if (!key) return conversations.value
  return conversations.value.filter((item) =>
    String(item.title || item.conversation_no || '').toLowerCase().includes(key)
  )
})

async function refreshConversations() {
  await store.loadConversations()
}

async function openConversation(item) {
  if (streaming.value) {
    ElMessage.warning('正在生成回复，请先停止或等待完成')
    return
  }
  await store.openConversation(item.id)
  if (item.customer_id) store.customerId = item.customer_id
}

async function handleSend(text) {
  await send(text)
}

function handleExample(question) {
  chatInputRef.value?.setText(question)
}

async function handleClear() {
  if (!messages.value.length) return
  try {
    await ElMessageBox.confirm('确认清空当前对话内容？历史会话记录不会被删除。', '清空对话', {
      confirmButtonText: '清空',
      cancelButtonText: '取消',
      type: 'warning'
    })
  } catch {
    return
  }
  clear()
  ElMessage.success('对话已清空')
}

async function handleNew() {
  if (streaming.value) {
    stopGenerating()
  }
  store.startNewConversation()
  ElMessage.success('已开启新会话')
}

async function removeCurrent() {
  if (!currentId.value) return
  try {
    await ElMessageBox.confirm('确认删除当前会话记录？', '删除会话', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await store.removeConversation(currentId.value)
    ElMessage.success('会话已删除')
  } catch {
    ElMessage.error('删除失败')
  }
}

onMounted(async () => {
  await store.loadConversations()
  const queryId = route.query.id || route.query.conversation_id
  if (queryId) {
    await store.openConversation(Number(queryId) || queryId)
  }
})

onBeforeUnmount(() => {
  if (streaming.value) stopGenerating()
})
</script>

<style scoped>
.chat-page {
  height: calc(100vh - 118px);
}

.chat-layout {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 14px;
}

.chat-side {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.chat-side__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  border-bottom: 1px solid var(--cs-border);
  font-size: 13px;
}

.chat-side__search {
  padding: 10px 12px 4px;
}

.chat-side__list {
  flex: 1;
  min-height: 0;
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.conversation {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 9px;
  border: 1px solid transparent;
  background: transparent;
  cursor: pointer;
  text-align: left;
  font-family: inherit;
  transition: background 0.16s ease;
}

.conversation:hover {
  background: #f4f7ff;
}

.conversation--active {
  background: var(--cs-primary-soft);
  border-color: #d7dfff;
}

.conversation__title {
  font-size: 13px;
  color: var(--cs-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.conversation--active .conversation__title {
  color: var(--cs-primary);
  font-weight: 500;
}

.conversation__meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  color: var(--cs-text-muted);
}

.conversation__status {
  color: #2c8a3f;
}

.conversation__status--closed {
  color: var(--cs-text-muted);
}

.chat-side__footer {
  border-top: 1px solid var(--cs-border);
  padding: 6px 10px;
  display: flex;
  justify-content: center;
}

.chat-main {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.chat-main__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--cs-border);
  flex-shrink: 0;
}

.chat-main__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--cs-text);
}

@media (max-width: 1024px) {
  .chat-layout {
    grid-template-columns: 1fr;
  }

  .chat-side {
    display: none;
  }
}
</style>
