/** Agent 任务跟踪：轮询任务状态、加载执行事件、取消任务。 */

import { computed, onScopeDispose, ref } from 'vue'
import * as taskApi from '@/api/task'
import { pickItems } from '@/utils/format'

/**
 * @param {string|number} initialTaskId 任务 ID（可为空，后续 setTaskId）
 * @param {number} interval 轮询间隔（毫秒）
 */
export function useAgentTask(initialTaskId = null, interval = 5000) {
  const taskId = ref(initialTaskId)
  const task = ref(null)
  const events = ref([])
  const loading = ref(false)
  const error = ref('')
  let timer = null

  const isRunning = computed(() =>
    ['pending', 'running', 'waiting_approval'].includes(task.value?.status)
  )
  const progress = computed(() => Number(task.value?.progress || 0))

  async function refresh() {
    if (!taskId.value) return null
    loading.value = true
    try {
      task.value = await taskApi.getTask(taskId.value)
      error.value = ''
    } catch (err) {
      error.value = '任务详情加载失败'
    } finally {
      loading.value = false
    }
    return task.value
  }

  async function loadEvents() {
    if (!taskId.value) return []
    try {
      events.value = pickItems(await taskApi.getTaskEvents(taskId.value))
    } catch {
      events.value = []
    }
    return events.value
  }

  async function cancel() {
    if (!taskId.value) return
    await taskApi.cancelTask(taskId.value)
    await refresh()
  }

  function stopPolling() {
    if (timer) {
      clearInterval(timer)
      timer = null
    }
  }

  function startPolling(delay = interval) {
    stopPolling()
    refresh()
    timer = setInterval(() => {
      if (!isRunning.value) {
        stopPolling()
        return
      }
      refresh()
    }, delay)
  }

  function setTaskId(id) {
    taskId.value = id
    if (id) startPolling()
  }

  onScopeDispose(stopPolling)

  return {
    taskId,
    task,
    events,
    loading,
    error,
    isRunning,
    progress,
    refresh,
    loadEvents,
    cancel,
    startPolling,
    stopPolling,
    setTaskId
  }
}
