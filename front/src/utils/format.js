/** 数据格式化工具：日期、金额、状态、耗时、以及后端分页/字段容错。 */

import { resolveStatus } from './constants'

const pad = (value) => String(value).padStart(2, '0')

/** 解析为 Date，非法值返回 null */
export function toDate(value) {
  if (!value) return null
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

/** 格式化日期：2026-12-03 */
export function formatDate(value) {
  const date = toDate(value)
  if (!date) return '—'
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** 格式化日期时间：2026-12-03 12:20 */
export function formatDateTime(value) {
  const date = toDate(value)
  if (!date) return '—'
  return `${formatDate(date)} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** 只取时分秒 */
export function formatTime(value) {
  const date = toDate(value)
  if (!date) return '—'
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

/** 相对时间：刚刚 / 5 分钟前 / 2 天前 */
export function formatRelativeTime(value) {
  const date = toDate(value)
  if (!date) return '—'
  const diff = Date.now() - date.getTime()
  if (diff < 0) return formatDateTime(date)
  const minute = 60 * 1000
  const hour = 60 * minute
  const day = 24 * hour
  if (diff < minute) return '刚刚'
  if (diff < hour) return `${Math.floor(diff / minute)} 分钟前`
  if (diff < day) return `${Math.floor(diff / hour)} 小时前`
  if (diff < 7 * day) return `${Math.floor(diff / day)} 天前`
  return formatDate(date)
}

/** 金额：¥1,234.50 */
export function formatMoney(value, symbol = '¥') {
  const number = Number(value)
  if (!Number.isFinite(number)) return `${symbol}0.00`
  const [integer, decimal] = number.toFixed(2).split('.')
  const withComma = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${symbol}${withComma}.${decimal}`
}

/** 整数千分位 */
export function formatNumber(value) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '0'
  return number.toLocaleString('zh-CN')
}

/** 百分比：0.87 → 87% */
export function formatPercent(value, fractionDigits = 0) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '—'
  const normalized = number > 1 ? number : number * 100
  return `${normalized.toFixed(fractionDigits)}%`
}

/** 耗时毫秒 → 1.2s / 320ms */
export function formatDuration(ms) {
  const number = Number(ms)
  if (!Number.isFinite(number) || number < 0) return '—'
  if (number < 1000) return `${Math.round(number)}ms`
  if (number < 60 * 1000) return `${(number / 1000).toFixed(1)}s`
  return `${Math.floor(number / 60000)}m${Math.round((number % 60000) / 1000)}s`
}

/** 状态中文名（分类见 utils/constants.js） */
export function formatStatus(category, value) {
  return resolveStatus(category, value).label
}

/** 文本截断 */
export function truncate(text, length = 30) {
  if (!text) return ''
  const str = String(text)
  return str.length > length ? `${str.slice(0, length)}…` : str
}

/** 安全取数组：兼容 {items} / {list} / {data} / 纯数组 */
export function pickItems(payload) {
  if (!payload) return []
  if (Array.isArray(payload)) return payload
  const candidates = [payload.items, payload.list, payload.records, payload.data, payload.results]
  for (const candidate of candidates) {
    if (Array.isArray(candidate)) return candidate
  }
  return []
}

/** 安全取总数 */
export function pickTotal(payload, fallback = 0) {
  if (!payload) return fallback
  if (Array.isArray(payload)) return payload.length
  const total = payload.total ?? payload.count ?? payload.total_count
  return Number.isFinite(Number(total)) ? Number(total) : fallback
}

/** 对象字段安全读取（支持 a.b.c） */
export function pick(obj, path, fallback = undefined) {
  if (!obj) return fallback
  const value = String(path)
    .split('.')
    .reduce((acc, key) => (acc == null ? undefined : acc[key]), obj)
  return value === undefined || value === null ? fallback : value
}

/** 从异常对象中提取可展示的中文提示 */
export function errorText(error, fallback = '请求失败，请稍后重试') {
  if (!error) return fallback
  const data = error.response?.data
  return (
    data?.message ||
    data?.detail ||
    error.message ||
    fallback
  )
}

/** 是否 404（接口未实现，页面按空态降级） */
export function isNotFound(error) {
  return error?.response?.status === 404
}

/** 对象转 JSON 字符串（用于展示工具参数） */
export function prettyJson(value) {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') {
    try {
      return JSON.stringify(JSON.parse(value), null, 2)
    } catch {
      return value
    }
  }
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}
