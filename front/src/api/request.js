/**
 * Axios 统一封装：
 * - baseURL 来自 VITE_API_BASE_URL（默认 /api/v1）
 * - 请求拦截注入 Bearer Token
 * - 响应拦截解包后端信封 {code, message, data}
 * - code !== 0 统一提示并 reject；401 清空令牌并跳转登录
 */

import axios from 'axios'
import { ElMessage } from 'element-plus'
import { clearAuth, getToken } from '@/utils/auth'

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1'

/** 拼接完整接口地址（供 fetch / EventSource 使用） */
export function buildApiUrl(path) {
  const base = String(API_BASE_URL).replace(/\/$/, '')
  return `${base}${path.startsWith('/') ? path : `/${path}`}`
}

const service = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' }
})

// 相同提示 1.5s 内只弹一次，避免后端未启动时刷屏
const messageCache = new Map()
function notify(type, text) {
  if (!text) return
  const key = `${type}:${text}`
  const now = Date.now()
  if (messageCache.has(key) && now - messageCache.get(key) < 1500) return
  messageCache.set(key, now)
  ElMessage({ type, message: text, duration: 3000, showClose: true })
}

let redirecting = false
function redirectToLogin() {
  if (redirecting) return
  redirecting = true
  const current = `${window.location.pathname}${window.location.search}`
  if (!current.startsWith('/login')) {
    window.location.href = `/login?redirect=${encodeURIComponent(current)}`
  }
  window.setTimeout(() => {
    redirecting = false
  }, 2000)
}

service.interceptors.request.use(
  (config) => {
    const token = getToken()
    if (token) {
      config.headers = config.headers || {}
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

service.interceptors.response.use(
  (response) => {
    // 文件下载等场景直接返回原始响应
    if (response.config?.responseType === 'blob') return response.data
    const body = response.data
    // 后端统一信封
    if (body && typeof body === 'object' && Object.prototype.hasOwnProperty.call(body, 'code')) {
      if (body.code === 0 || body.code === 200) return body.data
      const message = body.message || '业务处理失败'
      notify('error', message)
      const error = new Error(message)
      error.code = body.code
      error.payload = body
      return Promise.reject(error)
    }
    return body
  },
  (error) => {
    const status = error.response?.status
    const data = error.response?.data
    const message = data?.message || data?.detail || ''
    const url = String(error.config?.url || '')
    const isAuthEntry = url.includes('/auth/login') || url.includes('/auth/register')

    if (status === 401 && isAuthEntry) {
      // 登录/注册失败的 401 由页面提示，不做「登录过期」跳转
      error.silent = true
    } else if (status === 401) {
      clearAuth()
      notify('warning', '登录状态已过期，请重新登录')
      redirectToLogin()
    } else if (error.config?.silent) {
      // 轮询类静默请求不弹提示
      error.silent = true
    } else if (status === 403) {
      notify('error', message || '没有权限执行该操作')
    } else if (status === 404) {
      // 404 交由页面按“接口未就绪”降级，不弹全局提示
      error.silent = true
    } else if (status === 422) {
      notify('error', message || '请求参数校验失败')
    } else if (status >= 500) {
      notify('error', message || '服务端异常，请稍后重试')
    } else if (!error.response) {
      notify('error', '网络异常，请确认后端服务已启动（127.0.0.1:8000）')
    }
    return Promise.reject(error)
  }
)

export default service
