/** 任务状态：Agent 任务列表、统计与事件追踪。 */

import { ref } from 'vue'
import { defineStore } from 'pinia'
import * as taskApi from '@/api/task'
import { pickItems, pickTotal } from '@/utils/format'

export const useTaskStore = defineStore('task', () => {
  const tasks = ref([])
  const total = ref(0)
  const loading = ref(false)
  const stats = ref({})
  const current = ref(null)
  const events = ref([])

  /** 任务列表 */
  async function loadTasks(params = {}) {
    loading.value = true
    try {
      const data = await taskApi.listTasks({ page: 1, page_size: 10, ...params })
      tasks.value = pickItems(data)
      total.value = pickTotal(data, tasks.value.length)
      return data
    } finally {
      loading.value = false
    }
  }

  /** 任务详情 */
  async function loadTask(id) {
    loading.value = true
    try {
      current.value = await taskApi.getTask(id)
      return current.value
    } finally {
      loading.value = false
    }
  }

  /** 任务统计（后端未实现时返回空对象） */
  async function loadStats() {
    try {
      stats.value = (await taskApi.getTaskStats()) || {}
    } catch {
      stats.value = {}
    }
    return stats.value
  }

  /** 任务事件（执行过程追溯） */
  async function loadEvents(id) {
    try {
      events.value = pickItems(await taskApi.getTaskEvents(id))
    } catch {
      events.value = []
    }
    return events.value
  }

  /** 取消任务 */
  async function cancelTask(id) {
    await taskApi.cancelTask(id)
    const target = tasks.value.find((item) => String(item.id) === String(id))
    if (target) target.status = 'cancelled'
    if (current.value && String(current.value.id) === String(id)) current.value.status = 'cancelled'
  }

  return { tasks, total, loading, stats, current, events, loadTasks, loadTask, loadStats, loadEvents, cancelTask }
})
