/** Agent 状态：Agent 配置列表、详情与运行状态。 */

import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import * as agentApi from '@/api/agent'
import { pickItems } from '@/utils/format'

export const useAgentStore = defineStore('agent', () => {
  const agents = ref([])
  const total = ref(0)
  const loading = ref(false)
  const current = ref(null)
  const statusMap = ref({})

  const enabledAgents = computed(() => agents.value.filter((item) => item.is_enabled !== false))

  /** Agent 列表 */
  async function loadAgents(params = {}) {
    loading.value = true
    try {
      const data = await agentApi.listAgents({ page: 1, page_size: 50, ...params })
      agents.value = pickItems(data)
      total.value = Number(data?.total || agents.value.length)
      return agents.value
    } finally {
      loading.value = false
    }
  }

  /** Agent 详情 */
  async function loadAgent(id) {
    loading.value = true
    try {
      current.value = await agentApi.getAgent(id)
      return current.value
    } finally {
      loading.value = false
    }
  }

  /** Agent 运行状态（失败时不影响页面） */
  async function loadStatus(id) {
    try {
      statusMap.value[id] = await agentApi.getAgentStatus(id)
    } catch {
      statusMap.value[id] = { state: 'unknown' }
    }
    return statusMap.value[id]
  }

  /** 保存配置 */
  async function saveAgent(id, payload) {
    const data = await agentApi.updateAgent(id, payload)
    if (current.value && String(current.value.id) === String(id)) {
      current.value = { ...current.value, ...payload, ...(data || {}) }
    }
    const index = agents.value.findIndex((item) => String(item.id) === String(id))
    if (index >= 0) agents.value[index] = { ...agents.value[index], ...payload, ...(data || {}) }
    return data
  }

  /** 新建 Agent */
  async function createAgent(payload) {
    const data = await agentApi.createAgent(payload)
    await loadAgents()
    return data
  }

  /** 删除 Agent */
  async function removeAgent(id) {
    await agentApi.deleteAgent(id)
    agents.value = agents.value.filter((item) => String(item.id) !== String(id))
  }

  return {
    agents,
    total,
    loading,
    current,
    statusMap,
    enabledAgents,
    loadAgents,
    loadAgent,
    loadStatus,
    saveAgent,
    createAgent,
    removeAgent
  }
})
