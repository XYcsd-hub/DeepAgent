/** 聊天交互逻辑：发送消息、消费 SSE、停止生成、清空会话。 */

import { ref } from 'vue'
import { useChatStore } from '@/stores/chat'
import { useSSE } from './useSSE'
import { errorText } from '@/utils/format'

export function useChat() {
  const store = useChatStore()
  const { streaming: transportStreaming, start, stop } = useSSE()
  const sending = ref(false)
  const stopped = ref(false)

  /**
   * 发送一条消息并流式接收 Agent 回复
   * @param {string} text 用户输入
   */
  async function send(text) {
    const content = String(text || '').trim()
    if (!content || sending.value) return false

    store.addUserMessage(content)
    const assistant = store.startAssistantMessage()
    const assistantId = assistant.id
    sending.value = true
    stopped.value = false
    store.streaming = true

    try {
      await start('/chat/stream', {
        body: {
          message: content,
          session_id: store.currentNo || store.sessionId,
          conversation_id: store.currentId || undefined,
          customer_id: store.customerId || undefined
        },
        onEvent: (event) => {
          store.applyEvent(assistantId, event)
          if (event.type === 'done' || event.type === 'error') {
            store.streaming = false
          }
        }
      })
      store.finishMessage(assistantId)
    } catch (error) {
      if (error?.name === 'AbortError') {
        const target = store.messages.find((item) => item.id === assistantId)
        if (target && !target.content) target.content = '已停止生成。'
        stopped.value = true
        store.finishMessage(assistantId)
      } else {
        store.failMessage(assistantId, errorText(error, '对话服务暂不可用，请确认后端 /chat/stream 已启动'))
      }
    } finally {
      sending.value = false
      store.streaming = false
      // 刷新会话列表（标题 / 最后消息时间可能变化）
      if (store.currentId) store.loadConversations()
    }
    return true
  }

  /** 停止生成 */
  function stopGenerating() {
    stop()
    const last = [...store.messages].reverse().find((item) => item.role === 'assistant')
    if (last && !last.done) {
      last.done = true
      if (!last.content) last.content = '已停止生成。'
    }
    store.streaming = false
  }

  /** 清空当前对话上下文 */
  function clear() {
    stop()
    store.startNewConversation()
  }

  return { send, stopGenerating, clear, sending, stopped, streaming: transportStreaming }
}
