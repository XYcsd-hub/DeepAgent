/**
 * SSE 连接管理：fetch + ReadableStream 消费 text/event-stream。
 * 相比 EventSource 支持 POST JSON 与 Authorization 请求头。
 */

import { onScopeDispose, ref } from 'vue'
import { buildApiUrl } from '@/api/request'
import { authHeader } from '@/utils/auth'
import { createSSEParser } from '@/utils/eventParser'

/**
 * 发起流式请求并按事件回调
 * @param {string} path 接口路径（相对 VITE_API_BASE_URL）
 * @param {object} options { method, body, headers, signal, onEvent, onOpen }
 * @returns {Promise<{eventCount:number}>}
 */
export async function streamSSE(path, options = {}) {
  const { method = 'POST', body, headers = {}, signal, onEvent } = options
  const response = await fetch(buildApiUrl(path), {
    method,
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...authHeader(),
      ...headers
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal
  })

  if (!response.ok) {
    let detail = ''
    try {
      const text = await response.text()
      detail = String(text || '').slice(0, 200)
    } catch {
      detail = ''
    }
    const error = new Error(`流式请求失败（HTTP ${response.status}）${detail ? `：${detail}` : ''}`)
    error.status = response.status
    throw error
  }

  if (!response.body) {
    throw new Error('当前浏览器不支持流式响应（ReadableStream）')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  const parser = createSSEParser()
  let eventCount = 0

  try {
    // eslint-disable-next-line no-constant-condition
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      const chunk = decoder.decode(value, { stream: true })
      for (const event of parser.push(chunk)) {
        eventCount += 1
        onEvent?.(event)
      }
    }
    for (const event of parser.flush()) {
      eventCount += 1
      onEvent?.(event)
    }
  } finally {
    reader.releaseLock?.()
  }

  return { eventCount }
}

/** 组合式封装：start/stop + streaming 状态，组件卸载自动中断 */
export function useSSE() {
  const streaming = ref(false)
  let controller = null

  function stop() {
    if (controller) {
      controller.abort()
      controller = null
    }
    streaming.value = false
  }

  async function start(path, options = {}) {
    stop()
    controller = new AbortController()
    streaming.value = true
    try {
      return await streamSSE(path, { ...options, signal: controller.signal })
    } finally {
      streaming.value = false
      controller = null
    }
  }

  onScopeDispose(() => {
    if (controller) controller.abort()
  })

  return { streaming, start, stop }
}
