/** 路由权限控制：登录校验、已登录访问登录页跳转、页面标题。 */

import { getStoredUser, getToken } from '@/utils/auth'

/** 无需登录即可访问的路径 */
const WHITE_LIST = ['/login', '/register']

/** 读取用户角色列表（兼容 roles 数组与 role 单值） */
function rolesOf(user) {
  if (!user) return []
  if (Array.isArray(user.roles) && user.roles.length) return user.roles
  return [user.role].filter(Boolean)
}

/**
 * 注册全局守卫
 * @param {import('vue-router').Router} router
 */
export function setupRouterGuard(router) {
  router.beforeEach((to) => {
    const appTitle = import.meta.env.VITE_APP_TITLE || '智能客服与工单处理系统'
    document.title = to.meta?.title ? `${to.meta.title} · ${appTitle}` : appTitle

    const token = getToken()

    if (token) {
      // 已登录用户访问登录/注册页 → 工作台
      if (to.path === '/login' || to.path === '/register') {
        return { path: '/dashboard' }
      }
      const required = to.meta?.roles
      if (Array.isArray(required) && required.length) {
        const user = getStoredUser()
        // 布局加载 profile 前可能为空：先放行，由侧边栏随后按最新角色过滤
        if (user) {
          const roles = rolesOf(user)
          if (!roles.some((role) => required.includes(role))) {
            return { path: '/403' }
          }
        }
      }
      return true
    }

    if (WHITE_LIST.includes(to.path)) return true

    // 未登录 → 登录页并记录来源
    return {
      path: '/login',
      query: to.fullPath && to.fullPath !== '/dashboard' ? { redirect: to.fullPath } : {}
    }
  })

  router.afterEach((to) => {
    if (to.meta?.title) {
      // 兜底：动态路由切换后再次同步标题
      const appTitle = import.meta.env.VITE_APP_TITLE || '智能客服与工单处理系统'
      document.title = `${to.meta.title} · ${appTitle}`
    }
  })

  router.onError((error) => {
    // 动态 import 失败（例如发布后旧 chunk 失效）时回退首页
    if (String(error?.message || '').includes('Failed to fetch dynamically imported module')) {
      window.location.href = '/dashboard'
    }
  })
}
