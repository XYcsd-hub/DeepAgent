/**
 * 聊天状态：会话列表、消息流、SSE 事件增量写入。
 * 消息结构：
 * {
 *   id, role: 'user' | 'assistant', content,
 *   thinking: [{ text, timestamp }], plan: [{ step,title,agent,status }],
 *   toolCalls: [{ id,name,args,result,status,durationMs }],
 *   done, error, taskNo, elapsedMs, createdAt
 * }
 */

import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import * as chatApi from '@/api/chat'
import { extractText } from '@/utils/eventParser'
import { pickItems } from '@/utils/format'

let messageSeq = 0
const nextMessageId = () => `msg-${Date.now()}-${++messageSeq}`
const newSessionId = () =>
  `sess-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`

export const useChatStore = defineStore('chat', () => {
  const conversations = ref([])
  const conversationsLoading = ref(false)
  const messages = ref([])
  const currentId = ref(null)
  const currentNo = ref('')
  const sessionId = ref(newSessionId())
  const customerId = ref(null)
  const streaming = ref(false)

  const currentConversation = computed(
    () => conversations.value.find((item) => item.id === currentId.value) || null
  )
  const hasMessages = computed(() => messages.value.length > 0)

  /** 加载历史会话列表 */
  async function loadConversations(params = {}) {
    conversationsLoading.value = true
    try {
      const data = await chatApi.listConversations({ page: 1, page_size: 50, ...params })
      conversations.value = pickItems(data)
    } catch {
      conversations.value = []
    } finally {
      conversationsLoading.value = false
    }
  }

  /** 清空当前会话（仅前端） */
  function clearMessages() {
    messages.value = []
    currentId.value = null
    currentNo.value = ''
    sessionId.value = newSessionId()
  }

  /** 打开历史会话，载入消息 */
  async function openConversation(id) {
    if (!id) return
    try {
      const detail = await chatApi.getConversation(id)
      currentId.value = detail?.id || id
      currentNo.value = detail?.conversation_no || ''
      if (detail?.customer_id) customerId.value = detail.customer_id
      const list = pickItems(await chatApi.getMessages(id, { limit: 200 }))
      messages.value = list.map((item) => ({
        id: item.id || nextMessageId(),
        role: item.role === 'user' ? 'user' : 'assistant',
        content: item.content || '',
        thinking: [],
        plan: [],
        toolCalls: Array.isArray(item.tool_calls) ? item.tool_calls : [],
        done: true,
        error: null,
        createdAt: item.created_at || item.createdAt
      }))
    } catch {
      messages.value = []
    }
  }

  /** 新建会话（清空当前上下文并生成新 session_id） */
  function startNewConversation() {
    clearMessages()
    customerId.value = null
  }

  /** 追加用户消息 */
  function addUserMessage(text) {
    const message = {
      id: nextMessageId(),
      role: 'user',
      content: text,
      thinking: [],
      plan: [],
      toolCalls: [],
      done: true,
      error: null,
      createdAt: new Date().toISOString()
    }
    messages.value.push(message)
    return message
  }

  /** 创建一条正在生成的助手消息 */
  function startAssistantMessage() {
    const message = {
      id: nextMessageId(),
      role: 'assistant',
      content: '',
      thinking: [],
      plan: [],
      toolCalls: [],
      done: false,
      error: null,
      taskNo: '',
      elapsedMs: 0,
      createdAt: new Date().toISOString()
    }
    messages.value.push(message)
    return messages.value[messages.value.length - 1]
  }

  /** 根据事件类型增量写入助手消息 */
  function applyEvent(messageId, event) {
    const target = messages.value.find((item) => item.id === messageId)
    if (!target || !event) return
    const data = event.data ?? {}
    switch (event.type) {
      case 'thinking': {
        const text = extractText(data)
        if (text) target.thinking.push({ text, timestamp: event.timestamp })
        break
      }
      case 'plan': {
        const steps = data.steps || data.plan || data.items || []
        target.plan = Array.isArray(steps) ? steps : []
        break
      }
      case 'tool_call': {
        target.toolCalls.push({
          id: data.tool_call_id || data.id || `call-${Date.now()}-${target.toolCalls.length}`,
          name: data.tool || data.name || data.tool_name || '未知工具',
          args: data.arguments || data.args || {},
          result: null,
          status: 'running',
          durationMs: 0
        })
        break
      }
      case 'tool_result': {
        const name = data.tool || data.name || data.tool_name
        const pending =
          [...target.toolCalls]
            .reverse()
            .find((call) => call.status === 'running' && (!name || call.name === name)) ||
          [...target.toolCalls].reverse().find((call) => call.status === 'running')
        if (pending) {
          pending.status = data.success === false ? 'error' : 'success'
          pending.result = data.data ?? data.result ?? data.error ?? null
          pending.durationMs = Number(data.duration_ms || 0)
          pending.error = data.error || null
        }
        break
      }
      case 'message': {
        const text = extractText(data)
        if (text) target.content += text
        break
      }
      case 'done': {
        target.done = true
        target.taskNo = data.task_no || target.taskNo
        target.elapsedMs = Number(data.elapsed_ms || 0)
        if (!target.content && data.answer) target.content = data.answer
        if (data.session_id) sessionId.value = data.session_id
        if (data.conversation_id && !currentId.value) currentId.value = data.conversation_id
        // 用执行追踪器刷新计划步骤状态，避免完成后仍显示“待执行”
        const tracked = data.tracker?.steps
        if (target.plan.length) {
          target.plan = target.plan.map((step, index) => {
            const record = Array.isArray(tracked) ? tracked[index] : null
            const status = record?.status || (step.status === 'pending' ? 'success' : step.status)
            return { ...step, status, durationMs: record?.duration_ms ?? step.durationMs }
          })
        }
        break
      }
      case 'error': {
        target.error = data.message || data.error || '生成失败，请稍后重试'
        target.done = true
        break
      }
      default:
        break
    }
  }

  /** 生成结束 */
  function finishMessage(messageId) {
    const target = messages.value.find((item) => item.id === messageId)
    if (target) target.done = true
  }

  /** 生成失败 */
  function failMessage(messageId, errorText) {
    const target = messages.value.find((item) => item.id === messageId)
    if (target) {
      target.error = errorText || '响应中断，请稍后重试'
      target.done = true
    }
  }

  /** 删除一条会话记录 */
  async function removeConversation(id) {
    await chatApi.deleteConversation(id)
    conversations.value = conversations.value.filter((item) => item.id !== id)
    if (currentId.value === id) clearMessages()
  }

  return {
    conversations,
    conversationsLoading,
    messages,
    currentId,
    currentNo,
    sessionId,
    customerId,
    streaming,
    currentConversation,
    hasMessages,
    loadConversations,
    openConversation,
    startNewConversation,
    clearMessages,
    addUserMessage,
    startAssistantMessage,
    applyEvent,
    finishMessage,
    failMessage,
    removeConversation
  }
})
