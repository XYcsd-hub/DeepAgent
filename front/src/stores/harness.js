/**
 * Harness 状态：9 个面板的数据快照与错误标记。
 * 任一接口 404 / 后端未启动时只记录 errors[key]，不影响其他面板。
 */

import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import * as harnessApi from '@/api/harness'
import { isNotFound } from '@/utils/format'

/**
 * 后端 /harness/* 统一返回组件信封：
 * {component, available, data, error}
 * 这里解包为 data；available=false 时抛出可读错误，交由面板展示空态。
 */
function unwrapComponent(raw) {
  if (raw && typeof raw === 'object' && 'component' in raw && 'available' in raw) {
    if (raw.available === false) {
      const error = new Error(raw.error || `${raw.component} 组件不可用`)
      error.componentUnavailable = true
      throw error
    }
    return raw.data ?? {}
  }
  return raw ?? {}
}

export const useHarnessStore = defineStore('harness', () => {
  const overview = ref(null)
  const runtime = ref(null)
  const lifecycle = ref(null)
  const tools = ref(null)
  const permissions = ref(null)
  const memory = ref(null)
  const skills = ref(null)
  const events = ref(null)
  const state = ref(null)

  const loading = ref({})
  const errors = ref({})
  const lastUpdated = ref('')

  const loadedOnce = computed(() =>
    [overview, runtime, lifecycle, tools, permissions, memory, skills, events, state].some(
      (item) => item.value !== null
    )
  )

  const loaders = {
    overview: harnessApi.getOverview,
    runtime: harnessApi.getRuntime,
    lifecycle: harnessApi.getLifecycle,
    tools: harnessApi.getTools,
    permissions: harnessApi.getPermissions,
    memory: harnessApi.getMemory,
    skills: harnessApi.getSkills,
    events: harnessApi.getEvents,
    state: harnessApi.getState
  }

  const targets = { overview, runtime, lifecycle, tools, permissions, memory, skills, events, state }

  /**
   * 加载单个面板数据
   * @param {keyof loaders} key 面板 key
   * @param {boolean} force 是否强制刷新
   */
  async function load(key, force = true) {
    const loader = loaders[key]
    if (!loader) return null
    if (!force && targets[key].value !== null) return targets[key].value
    loading.value = { ...loading.value, [key]: true }
    errors.value = { ...errors.value, [key]: null }
    try {
      const data = unwrapComponent(await loader())
      targets[key].value = data ?? {}
      lastUpdated.value = new Date().toISOString()
      return targets[key].value
    } catch (error) {
      targets[key].value = null
      errors.value = {
        ...errors.value,
        [key]: error.componentUnavailable
          ? error.message
          : isNotFound(error)
            ? '接口尚未提供（404）'
            : '数据加载失败，请确认后端服务已启动'
      }
      return null
    } finally {
      loading.value = { ...loading.value, [key]: false }
    }
  }

  /** 并发加载多个面板 */
  async function loadMany(keys = []) {
    await Promise.all(keys.map((key) => load(key)))
  }

  /** 总览页需要的核心面板 */
  async function loadOverviewBundle() {
    await loadMany(['overview', 'runtime', 'lifecycle', 'tools', 'skills'])
  }

  return {
    overview,
    runtime,
    lifecycle,
    tools,
    permissions,
    memory,
    skills,
    events,
    state,
    loading,
    errors,
    lastUpdated,
    loadedOnce,
    load,
    loadMany,
    loadOverviewBundle
  }
})
