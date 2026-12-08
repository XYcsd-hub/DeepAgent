/**
 * SSE 事件解析：把 fetch ReadableStream 的文本块解析为结构化事件。
 * 后端事件体： "data: {\"type\": \"thinking\", \"data\": {...}, \"timestamp\": \"...\"}\n\n"
 */

/** 解析单个 SSE 数据块（不含分隔空行） */
export function parseSSEBlock(raw) {
  const block = String(raw || '').trim()
  if (!block) return null
  const lines = block.split('\n')
  let event = 'message'
  let id = ''
  const dataLines = []
  for (const line of lines) {
    if (line.startsWith(':')) continue
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('id:')) id = line.slice(3).trim()
    else if (line.startsWith('data:')) dataLines.push(line.slice(5).replace(/^ /, ''))
    else if (line.startsWith('retry:')) continue
  }
  if (!dataLines.length) return null
  const dataText = dataLines.join('\n')
  let data = dataText
  try {
    data = JSON.parse(dataText)
  } catch {
    data = dataText
  }
  return { event, id, data, raw: block }
}

/** 归一化：兼容 {type,data,timestamp} 与 {event,payload} 两种形态 */
export function normalizeEvent(parsed) {
  if (!parsed) return null
  const payload = parsed.data
  if (payload && typeof payload === 'object' && (payload.type || payload.event_type)) {
    return {
      type: payload.type || payload.event_type,
      data: payload.data ?? payload.payload ?? {},
      timestamp: payload.timestamp || new Date().toISOString(),
      raw: parsed.raw
    }
  }
  return {
    type: parsed.event || 'message',
    data: payload,
    timestamp: new Date().toISOString(),
    raw: parsed.raw
  }
}

/**
 * 创建增量解析器：push(chunk) 返回本次解析出的事件数组，flush() 返回残留事件。
 * 兼容 \r\n 与跨 chunk 截断。
 */
export function createSSEParser() {
  let buffer = ''
  return {
    push(chunk) {
      buffer += String(chunk || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n')
      const events = []
      let index = buffer.indexOf('\n\n')
      while (index >= 0) {
        const raw = buffer.slice(0, index)
        buffer = buffer.slice(index + 2)
        const event = normalizeEvent(parseSSEBlock(raw))
        if (event) events.push(event)
        index = buffer.indexOf('\n\n')
      }
      return events
    },
    flush() {
      const rest = buffer.trim()
      buffer = ''
      if (!rest) return []
      const event = normalizeEvent(parseSSEBlock(rest))
      return event ? [event] : []
    }
  }
}

/** 是否为结束事件 */
export function isDoneEvent(event) {
  return event?.type === 'done' || event?.type === 'end' || event?.data?.done === true
}

/** 是否为错误事件 */
export function isErrorEvent(event) {
  return event?.type === 'error'
}

/**
 * 从事件中尽量取出一段可展示文本（不同 Agent 实现字段略有差异）。
 * @param {any} data 事件数据体
 * @returns {string}
 */
export function extractText(data) {
  if (data == null) return ''
  if (typeof data === 'string') return data
  return (
    data.content ??
    data.text ??
    data.delta ??
    data.message ??
    data.answer ??
    data.chunk ??
    ''
  )
}
