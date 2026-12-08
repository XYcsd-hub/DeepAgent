/**
 * 权限判断：基于当前登录角色做前端按钮级显隐。
 * 后端仍会做最终校验，前端只负责交互体验。
 */

import { computed } from 'vue'
import { useUserStore } from '@/stores/user'

/** 角色 → 权限清单（* 表示全部） */
export const ROLE_PERMISSIONS = {
  admin: ['*'],
  agent: [
    'customer:read',
    'order:read',
    'order:write',
    'logistics:read',
    'refund:read',
    'refund:approve',
    'complaint:read',
    'complaint:write',
    'complaint:analyze',
    'ticket:read',
    'ticket:write',
    'ticket:assign',
    'ticket:close',
    'knowledge:read',
    'knowledge:write',
    'agent:read',
    'harness:read',
    'tool:read',
    'tool:execute',
    'monitor:read'
  ],
  customer: ['customer:read', 'order:read', 'ticket:read', 'knowledge:read']
}

export function usePermission() {
  const userStore = useUserStore()

  const role = computed(() => userStore.role || 'customer')
  const permissions = computed(() => ROLE_PERMISSIONS[role.value] || [])
  const isAdmin = computed(() => role.value === 'admin')
  const isAgent = computed(() => ['admin', 'agent'].includes(role.value))

  /** 是否属于给定角色（支持数组 / 多参数） */
  function hasRole(...roles) {
    const list = roles.flat()
    return list.includes(role.value)
  }

  /** 是否具备某个权限，如 can('refund:approve') */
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

  return { role, permissions, isAdmin, isAgent, hasRole, can, canAny, canAll }
}
