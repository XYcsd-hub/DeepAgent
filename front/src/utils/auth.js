/** Token 与本地登录态管理（localStorage，键名统一 cs_ 前缀）。 */

const TOKEN_KEY = 'cs_token'
const REFRESH_KEY = 'cs_refresh_token'
const USER_KEY = 'cs_user'

/** 读取访问令牌 */
export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}

/** 写入访问令牌 */
export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
}

/** 读取刷新令牌 */
export function getRefreshToken() {
  return localStorage.getItem(REFRESH_KEY) || ''
}

/** 写入刷新令牌 */
export function setRefreshToken(token) {
  if (token) localStorage.setItem(REFRESH_KEY, token)
}

/** 读取缓存的用户信息（刷新页面后首屏可用） */
export function getStoredUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || 'null')
  } catch {
    return null
  }
}

/** 缓存用户信息 */
export function setStoredUser(user) {
  try {
    localStorage.setItem(USER_KEY, JSON.stringify(user || null))
  } catch {
    /* 忽略隐私模式下的写入异常 */
  }
}

/** 清空全部登录态 */
export function clearAuth() {
  ;[TOKEN_KEY, REFRESH_KEY, USER_KEY].forEach((key) => localStorage.removeItem(key))
}

/** 是否已登录 */
export function isLoggedIn() {
  return Boolean(getToken())
}

/** 生成 Authorization 请求头 */
export function authHeader() {
  const token = getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}
