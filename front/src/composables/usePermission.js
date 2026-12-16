/**
 * 权限判断：优先使用后端 /auth/me 下发的真实权限码，缺失时才回退到角色映射。
 * 后端仍会做最终校验，前端只负责交互体验。
 */

import { computed } from 'vue'
import { useUserStore } from '@/stores/user'

export const STAFF_ROLES = ['admin', 'supervisor', 'agent', 'ticket_handler']

/** 角色 → 权限清单（与 back/app/core/rbac_catalog.py 保持一致；* 表示全部） */
export const ROLE_PERMISSIONS = {
  admin: ['*'],
  supervisor: [
    'system:user:read',
    'system:role:read',
    'system:monitor:read',
    'customer:read',
    'customer:write',
    'order:read',
    'order:write',
    'logistics:read',
    'logistics:write',
    'refund:read',
    'refund:create',
    'refund:write',
    'complaint:read',
    'complaint:create',
    'complaint:write',
    'ticket:read',
    'ticket:create',
    'ticket:write',
    'ticket:assign',
    'knowledge:read',
    'knowledge:write',
    'agent:run',
    'chat:use',
    'memory:read',
    'memory:write',
    'sandbox:execute',
    'sandbox:workspace'
  ],
  agent: [
    'customer:read',
    'customer:write',
    'order:read',
    'order:write',
    'logistics:read',
    'logistics:write',
    'refund:read',
    'refund:create',
    'refund:write',
    'complaint:read',
    'complaint:create',
    'complaint:write',
    'ticket:read',
    'ticket:create',
    'ticket:write',
    'ticket:assign',
    'knowledge:read',
    'agent:run',
    'chat:use',
    'memory:read',
    'memory:write',
    'sandbox:execute',
    'sandbox:workspace'
  ],
  ticket_handler: [
    'customer:read',
    'order:read',
    'logistics:read',
    'refund:read',
    'refund:create',
    'complaint:read',
    'complaint:create',
    'ticket:read',
    'ticket:create',
    'ticket:write',
    'ticket:assign',
    'knowledge:read'
  ],
  customer: [
    'order:read',
    'logistics:read',
    'refund:read',
    'refund:create',
    'refund:write',
    'complaint:read',
    'complaint:create',
    'ticket:read',
    'ticket:create',
    'knowledge:read',
    'chat:use'
  ]
}

export function usePermission() {
  const userStore = useUserStore()

  const role = computed(() => userStore.role || 'customer')
  const roles = computed(() => {
    const list = userStore.roles
    if (Array.isArray(list) && list.length) return list
    return role.value ? [role.value] : []
  })
  const permissions = computed(() => {
    // 后端 /auth/login 与 /auth/me 的 user.permissions 为权威权限码
    if (Array.isArray(userStore.profile?.permissions)) {
      return userStore.profile.permissions
    }
    return ROLE_PERMISSIONS[role.value] || []
  })
  const isAdmin = computed(() => roles.value.includes('admin'))
  const isAgent = computed(() => roles.value.some((item) => ['admin', 'agent'].includes(item)))
  const isStaff = computed(() => roles.value.some((item) => STAFF_ROLES.includes(item)))

  /** 是否属于给定角色（支持数组 / 多参数） */
  function hasRole(...list) {
    const allowed = list.flat()
    return roles.value.some((item) => allowed.includes(item))
  }

  /** 是否具备某个权限，如 can('ticket:assign') */
  function can(permission) {
    if (!permission) return true
    const list = permissions.value
    if (list.includes('*')) return true
    if (list.includes(permission)) return true
    const [resource] = String(permission).split(':')
    return list.includes(`${resource}:*`)
  }

  /** 具备任意一个权限 */
  function canAny(list = []) {
    return list.some((item) => can(item))
  }

  /** 具备全部权限 */
  function canAll(list = []) {
    return list.every((item) => can(item))
  }

  return { role, roles, permissions, isAdmin, isAgent, isStaff, hasRole, can, canAny, canAll }
}
