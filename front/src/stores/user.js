/** 用户状态：登录令牌、个人资料、登录/登出/资料刷新。 */

import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import * as authApi from '@/api/auth'
import {
  clearAuth,
  getRefreshToken,
  getStoredUser,
  getToken,
  setRefreshToken,
  setStoredUser,
  setToken
} from '@/utils/auth'

export const useUserStore = defineStore('user', () => {
  const token = ref(getToken())
  const profile = ref(getStoredUser())
  const loading = ref(false)

  const isLoggedIn = computed(() => Boolean(token.value))
  const role = computed(() => profile.value?.role || '')
  const roles = computed(() => {
    const value = profile.value?.roles
    if (Array.isArray(value) && value.length) return value
    return role.value ? [role.value] : []
  })
  const isAdmin = computed(() => roles.value.includes('admin'))
  const displayName = computed(
    () => profile.value?.full_name || profile.value?.username || '未登录'
  )
  const initial = computed(() => (displayName.value || 'U').slice(0, 1).toUpperCase())

  /** 登录：保存双令牌并拉取用户资料 */
  async function login(payload) {
    loading.value = true
    try {
      const data = await authApi.login(payload)
      token.value = data?.access_token || ''
      setToken(token.value)
      if (data?.refresh_token) setRefreshToken(data.refresh_token)
      if (data?.user) {
        profile.value = data.user
        setStoredUser(data.user)
      } else {
        await loadProfile()
      }
      return data
    } finally {
      loading.value = false
    }
  }

  /** 拉取 /auth/me 并缓存 */
  async function loadProfile() {
    const data = await authApi.getCurrentUser()
    if (data) {
      profile.value = data
      setStoredUser(data)
    }
    return data
  }

  /** 刷新令牌（预留：401 时可接自动续期） */
  async function refresh() {
    const refreshTokenValue = getRefreshToken()
    if (!refreshTokenValue) return null
    const data = await authApi.refreshToken({ refresh_token: refreshTokenValue })
    if (data?.access_token) {
      token.value = data.access_token
      setToken(data.access_token)
      if (data.refresh_token) setRefreshToken(data.refresh_token)
    }
    return data
  }

  /** 退出登录（后端失败也清理本地态） */
  async function logout() {
    try {
      if (token.value) await authApi.logout()
    } catch {
      /* 忽略登出接口异常 */
    } finally {
      token.value = ''
      profile.value = null
      clearAuth()
    }
  }

  /** 本地合并资料（个人中心保存后调用） */
  function updateProfile(patch) {
    profile.value = { ...(profile.value || {}), ...(patch || {}) }
    setStoredUser(profile.value)
  }

  function reset() {
    token.value = ''
    profile.value = null
    clearAuth()
  }

  return {
    token,
    profile,
    loading,
    isLoggedIn,
    role,
    roles,
    isAdmin,
    displayName,
    initial,
    login,
    loadProfile,
    refresh,
    logout,
    updateProfile,
    reset
  }
})
