/** 客服对话接口（会话管理 + 同步/流式对话）。 */

import request, { buildApiUrl } from './request'

/** 创建会话 */
export function createConversation(data) {
  return request.post('/chat/conversations', data)
}

/** 会话列表 */
export function listConversations(params) {
  return request.get('/chat/conversations', { params })
}

/** 会话详情 */
export function getConversation(id) {
  return request.get(`/chat/conversations/${id}`)
}

/** 会话消息列表 */
export function getMessages(id, params) {
  return request.get(`/chat/conversations/${id}/messages`, { params })
}

/** 删除会话 */
export function deleteConversation(id) {
  return request.delete(`/chat/conversations/${id}`)
}

/** 同步对话（一次性返回完整回答） */
export function completeChat(data) {
  return request.post('/chat/completions', data)
}

/** 流式对话地址（fetch + ReadableStream 使用） */
export function streamChatUrl() {
  return buildApiUrl('/chat/stream')
}

/** 事件流地址（EventSource 使用，token 需由调用方附加） */
export function eventStreamUrl() {
  return buildApiUrl('/events/stream')
}
