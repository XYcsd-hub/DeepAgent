/** Agent 任务接口。 */

import request from './request'

/** 任务列表 */
export function listTasks(params) {
  return request.get('/tasks', { params })
}

/** 创建任务 */
export function createTask(data) {
  return request.post('/tasks', data)
}

/** 任务详情 */
export function getTask(id) {
  return request.get(`/tasks/${id}`)
}

/** 取消任务 */
export function cancelTask(id, data) {
  return request.post(`/tasks/${id}/cancel`, data || {})
}

/** 任务事件流（按任务追溯执行过程） */
export function getTaskEvents(id, params) {
  return request.get(`/tasks/${id}/events`, { params })
}

/** 任务统计概览 */
export function getTaskStats() {
  return request.get('/tasks/stats/overview')
}
